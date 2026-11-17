/**
 * Thin, typed-by-convention API client.
 *
 * Every backend error follows the same envelope:
 *   { error: { code, message, hint, details } }
 * and is re-thrown here as an `ApiError` so the UI can render a precise toast
 * for any failure without touching the response shape at the call site.
 */

// API base URL — comes exclusively from the build-time env var VITE_API_BASE
// (Vite inlines `import.meta.env.*` into the bundle; CRA would use REACT_APP_*).
//
//   "" (default)   → same-origin: the Vite dev server proxies /api in development
//                    and Nginx proxies /api in production.
//   "http://…:8000" → the browser calls the API on another origin (CORS applies).
const RAW_BASE = import.meta.env.VITE_API_BASE ?? '';
const BASE = RAW_BASE.replace(/\/+$/, ''); // tolerate a trailing slash

export class ApiError extends Error {
  constructor({ code, message, hint, details }, status) {
    super(message || 'Request failed.');
    this.name = 'ApiError';
    this.code = code || `http_${status}`;
    this.hint = hint || null;
    this.details = details || null;
    this.status = status;
  }
}

async function parsePayload(response) {
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      return await response.json();
    } catch {
      return null;
    }
  }
  return response.blob();
}

async function request(path, { method = 'GET', body, signal, headers = {} } = {}) {
  const init = { method, signal, headers: { ...headers } };
  if (body !== undefined && body !== null) {
    if (body instanceof FormData || body instanceof Blob || typeof body === 'string') {
      init.body = body;
    } else {
      init.body = JSON.stringify(body);
      init.headers['Content-Type'] = 'application/json';
    }
  }

  let response;
  try {
    response = await fetch(`${BASE}${path}`, init);
  } catch (cause) {
    throw new ApiError(
      {
        code: 'network_error',
        message: 'Cannot reach the server.',
        hint: 'The API could not be reached — is the backend service running? See README → Troubleshooting.',
      },
      0,
    );
  }

  const payload = await parsePayload(response);
  if (!response.ok) {
    const envelope =
      payload && typeof payload === 'object' && payload.error
        ? payload.error
        : {
            code: `http_${response.status}`,
            message: `The server responded with ${response.status}.`,
            hint: null,
          };
    throw new ApiError(envelope, response.status);
  }
  return payload;
}

export const api = {
  get: (path, options) => request(path, { ...options, method: 'GET' }),
  post: (path, body, options) => request(path, { ...options, method: 'POST', body }),
  put: (path, body, options) => request(path, { ...options, method: 'PUT', body }),
  del: (path, options) => request(path, { ...options, method: 'DELETE' }),
};

/**
 * Upload with real progress feedback (XHR is still the simplest way to get
 * progress events for a multipart body).
 */
export function uploadDataset(file, { onProgress } = {}) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append('file', file, file.name);

    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${BASE}/api/dataset/upload`);

    xhr.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    });

    xhr.addEventListener('load', () => {
      let payload = null;
      try {
        payload = JSON.parse(xhr.responseText);
      } catch {
        payload = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(payload);
      } else {
        reject(
          new ApiError(
            payload?.error || {
              code: `http_${xhr.status}`,
              message: 'Upload failed on the server.',
            },
            xhr.status,
          ),
        );
      }
    });

    xhr.addEventListener('error', () =>
      reject(
        new ApiError(
          {
            code: 'network_error',
            message: 'Cannot reach the server.',
            hint: 'The API could not be reached — is the backend service running? See README → Troubleshooting.',
          },
          0,
        ),
      ),
    );

    xhr.addEventListener('abort', () =>
      reject(new ApiError({ code: 'aborted', message: 'Upload cancelled.' }, 0)),
    );

    xhr.send(form);
  });
}

function filenameFromDisposition(header, fallback) {
  if (!header) return fallback;
  const utf8Match = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8Match) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      /* fall through to the plain variant */
    }
  }
  const plainMatch = /filename="?([^";]+)"?/i.exec(header);
  return plainMatch ? plainMatch[1] : fallback;
}

/** Fetch a binary endpoint (CSV / XLSX) and trigger a browser download. */
export async function downloadFile(path, fallbackName) {
  const response = await fetch(`${BASE}${path}`);
  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    throw new ApiError(
      payload?.error || {
        code: `http_${response.status}`,
        message: 'The download could not be prepared.',
      },
      response.status,
    );
  }

  const blob = await response.blob();
  const name = filenameFromDisposition(
    response.headers.get('Content-Disposition'),
    fallbackName,
  );
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // Give the browser a tick before releasing the object URL.
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  return name;
}
