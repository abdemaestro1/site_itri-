"""Robust ingestion of CSV / Excel files into a clean ``pandas.DataFrame``.

Real-world files are messy: mixed encodings, ``;`` separators, UTF-8 BOMs,
legacy ``.xls`` workbooks, malformed rows, duplicated headers... This module
absorbs all of that variability and reports what it had to fix, so the UI can
show honest warnings instead of failing with a stack trace.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import BinaryIO

import numpy as np
import pandas as pd

from ..config import settings
from ..errors import DataError, FileTooLargeError, PayloadError, UnsupportedFileError

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
_UNNAMED_PATTERN = re.compile(r"^unnamed:\s*\d+$", re.IGNORECASE)


def _decode(data: bytes) -> tuple[str, str]:
    """Try increasingly permissive encodings until the bytes decode."""
    for encoding in _ENCODINGS:
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    # latin-1 decodes any byte sequence, so this is unreachable in practice.
    return data.decode("latin-1", errors="replace"), "latin-1"


def _sniff_separator(text: str, filename: str) -> str:
    """Detect the column separator used by a delimited text file."""
    lower = filename.lower()
    if lower.endswith(".tsv"):
        return "\t"
    sample = text[:50_000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        # Fall back to the most common separator actually present.
        counts = {sep: sample.count(sep) for sep in (",", ";", "\t")}
        best = max(counts, key=counts.get)
        return best if counts[best] > 0 else ","


def _read_delimited(data: bytes, filename: str) -> tuple[pd.DataFrame, list[str]]:
    text, encoding = _decode(data)
    warnings: list[str] = []
    if encoding not in ("utf-8", "utf-8-sig"):
        warnings.append(f"File decoded as **{encoding}** (no UTF-8 signature found).")

    separator = _sniff_separator(text, filename)
    if separator == ";":
        warnings.append("Detected `;` as the column separator instead of `,`.")
    elif separator == "\t":
        warnings.append("Detected tab characters as the column separator.")

    buffer = io.StringIO(text)
    try:
        frame = pd.read_csv(buffer, sep=separator)
    except pd.errors.ParserError:
        buffer.seek(0)
        frame = pd.read_csv(buffer, sep=separator, on_bad_lines="skip")
        warnings.append("Malformed rows were found and **skipped** during import.")
    except pd.errors.EmptyDataError as exc:
        raise DataError(
            "The file contains no parsable data.",
            hint="Make sure the first row contains column headers.",
        ) from exc
    return frame, warnings


def _read_excel(data: bytes, filename: str) -> tuple[pd.DataFrame, list[str]]:
    warnings: list[str] = []
    lower = filename.lower()
    if lower.endswith((".xlsx", ".xlsm")) and not zipfile.is_zipfile(io.BytesIO(data)):
        raise UnsupportedFileError(
            "The file extension says Excel but the content is not a valid workbook.",
            hint="Re-save the file as `.xlsx` from Excel or LibreOffice.",
        )
    try:
        sheet_names = pd.ExcelFile(io.BytesIO(data)).sheet_names
    except Exception as exc:  # noqa: BLE001 - surfaced as a friendly message
        raise DataError(
            "The Excel workbook could not be opened.",
            hint=f"Details: {type(exc).__name__}: {exc}",
        ) from exc

    try:
        frame = pd.read_excel(io.BytesIO(data), sheet_name=0, engine=None)
    except Exception as exc:  # noqa: BLE001
        raise DataError(
            "The first sheet of the workbook could not be read.",
            hint=f"Details: {type(exc).__name__}: {exc}",
        ) from exc

    if len(sheet_names) > 1:
        others = ", ".join(sheet_names[1:4])
        warnings.append(
            f"The workbook contains {len(sheet_names)} sheets — only **{sheet_names[0]}** "
            f"was imported (others: {others}{'…' if len(sheet_names) > 4 else ''})."
        )
    return frame, warnings


def _sanitise_columns(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Normalise headers: strip whitespace, drop empty ones, de-duplicate."""
    warnings: list[str] = []
    renamed: dict[object, str] = {}
    used: dict[str, int] = {}
    empty_columns: list[str] = []

    for column in frame.columns:
        label = str(column).strip()
        label = re.sub(r"\s+", " ", label)
        if not label or _UNNAMED_PATTERN.match(label):
            empty_columns.append(str(column))
            continue
        if label in used:
            used[label] += 1
            label = f"{label}_{used[label]}"
        else:
            used[label] = 1
        renamed[column] = label

    if empty_columns:
        frame = frame.drop(columns=empty_columns)
        warnings.append(
            f"{len(empty_columns)} unnamed/empty column(s) were removed during import."
        )
    frame = frame.rename(columns=renamed)
    frame.columns = [str(column) for column in frame.columns]
    return frame, warnings


def _cap_size(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    warnings: list[str] = []
    if len(frame) > settings.max_rows:
        warnings.append(
            f"Dataset truncated from {len(frame):,} to {settings.max_rows:,} rows "
            "(server row limit)."
        )
        frame = frame.head(settings.max_rows)
    if frame.shape[1] > settings.max_columns:
        warnings.append(
            f"Dataset truncated from {frame.shape[1]} to {settings.max_columns} columns "
            "(server column limit)."
        )
        frame = frame.iloc[:, : settings.max_columns]
    return frame, warnings


def read_table(source: BinaryIO | bytes, filename: str) -> tuple[pd.DataFrame, list[str]]:
    """Read an uploaded file into a validated DataFrame plus import warnings."""
    if not filename or "." not in filename:
        raise UnsupportedFileError(
            "The uploaded file has no extension.",
            hint="Supported formats: CSV, TSV, XLS, XLSX.",
        )

    extension = "." + filename.rsplit(".", 1)[1].lower()
    if extension not in settings.allowed_extensions:
        raise UnsupportedFileError(
            f"Unsupported file type `{extension}`.",
            hint="Supported formats: " + ", ".join(settings.allowed_extensions) + ".",
        )

    data = source.read() if hasattr(source, "read") else bytes(source)
    if not data:
        raise PayloadError(
            "The uploaded file is empty.",
            hint="Export the dataset again and re-upload it.",
        )
    if len(data) > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"The file is {len(data) / 1024 / 1024:.1f} MB which exceeds the "
            f"{settings.max_upload_mb} MB limit.",
            hint="Split the dataset into smaller chunks or filter it before uploading.",
        )

    if extension in (".csv", ".tsv", ".txt"):
        frame, warnings = _read_delimited(data, filename)
    else:
        frame, warnings = _read_excel(data, filename)

    if frame.empty and frame.shape[1] == 0:
        raise DataError(
            "No columns were detected in the file.",
            hint="Check that the first row contains the column headers.",
        )

    frame, column_warnings = _sanitise_columns(frame)
    warnings.extend(column_warnings)

    # Drop rows/columns that are completely empty.
    before_rows, before_cols = frame.shape
    frame = frame.dropna(axis=0, how="all").dropna(axis=1, how="all")
    if frame.shape[0] < before_rows:
        warnings.append(f"{before_rows - frame.shape[0]} completely empty row(s) removed.")
    if frame.shape[1] < before_cols:
        warnings.append(f"{before_cols - frame.shape[1]} completely empty column(s) removed.")

    if frame.shape[1] == 0:
        raise DataError(
            "Every column in the file was empty.",
            hint="The file may be a template without data.",
        )
    if frame.shape[0] == 0:
        raise DataError(
            "The file contains headers but no data rows.",
            hint="Add at least one observation row and re-upload.",
        )

    frame, size_warnings = _cap_size(frame)
    warnings.extend(size_warnings)

    # Infinite values are not usable by scikit-learn — convert them to missing
    # and remember the counts so the anomaly engine can justify the treatment.
    infinite_counts: dict[str, int] = {}
    for column in frame.columns:
        series = frame[column]
        if pd.api.types.is_float_dtype(series):
            mask = np.isinf(series.to_numpy(dtype="float64", na_value=np.nan))
            count = int(mask.sum())
            if count:
                infinite_counts[str(column)] = count
    if infinite_counts:
        frame = frame.replace([np.inf, -np.inf], np.nan)
        total = sum(infinite_counts.values())
        warnings.append(
            f"{total} infinite value(s) in {len(infinite_counts)} column(s) "
            "converted to missing values."
        )

    frame = frame.reset_index(drop=True)
    frame.attrs["infinite_counts"] = infinite_counts
    return frame, warnings
