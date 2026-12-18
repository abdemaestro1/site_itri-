import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { ApiError, api, downloadFile, uploadDataset } from '../api/client';

const STORAGE_SESSION = 'dataprep.session';
const STORAGE_THEME = 'dataprep.theme';

const AppContext = createContext(null);

const EMPTY_DECISIONS = {};
const DEFAULT_OPTIONS = { drop_duplicates: true, drop_missing_target: true };
// SMOTE balancing config — `sampling_strategy` is the target minority/majority
// ratio (1.0 = fully balanced).
const DEFAULT_BALANCING = { enabled: false, sampling_strategy: 1.0, k_neighbors: 5 };

let toastCounter = 0;

/**
 * Global application state: dataset session, configuration, EDA, analysis,
 * user decisions, plan, preview and execution result — plus toasts, theme and
 * busy flags. Every page reads from here, so a browser refresh (or a deep
 * link) can always rebuild the exact same working context.
 */
export function AppProvider({ children }) {
  const [dataset, setDataset] = useState(null);
  const [config, setConfig] = useState(null);
  const [profile, setProfile] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [decisions, setDecisions] = useState(EMPTY_DECISIONS);
  const [options, setOptions] = useState(DEFAULT_OPTIONS);
  const [balancing, setBalancing] = useState(DEFAULT_BALANCING);
  const [imbalance, setImbalance] = useState(null);
  const [plan, setPlan] = useState(null);
  const [preview, setPreview] = useState(null);
  const [execution, setExecution] = useState(null);
  // Confusion matrix of the last run — null for regression / unsupervised /
  // not-yet-computed (the API then carries a human-readable reason instead).
  const [confusion, setConfusion] = useState(null);
  // Feature selection (step 4): the last run payload + the applied keep-list.
  // Both persist server-side, so a reload restores the wizard where it was.
  const [featureSelection, setFeatureSelection] = useState(null);
  const [selectedFeatures, setSelectedFeatures] = useState(null);
  // Column inventory + target preview for the wizard's first step.
  const [featureMeta, setFeatureMeta] = useState(null);

  const [busy, setBusy] = useState({});
  const [restoring, setRestoring] = useState(true);
  const [toasts, setToasts] = useState([]);
  const [theme, setTheme] = useState(() => {
    const stored = typeof localStorage !== 'undefined' ? localStorage.getItem(STORAGE_THEME) : null;
    return stored === 'light' ? 'light' : 'dark';
  });

  // Guards against two restores racing (StrictMode mounts effects twice).
  const restoreStarted = useRef(false);

  /* ------------------------------------------------------------------ */
  /* Toasts & theme                                                      */
  /* ------------------------------------------------------------------ */
  const dismissToast = useCallback((id) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const pushToast = useCallback(
    (toast) => {
      const id = ++toastCounter;
      setToasts((current) => [
        ...current.slice(-3),
        { id, type: 'info', duration: 6000, ...toast },
      ]);
      const duration = toast.duration ?? 6000;
      if (duration > 0) {
        setTimeout(() => dismissToast(id), duration);
      }
      return id;
    },
    [dismissToast],
  );

  const notifyError = useCallback(
    (error) => {
      if (error instanceof ApiError) {
        pushToast({
          type: 'error',
          title: error.message,
          description: error.hint || (error.details ? JSON.stringify(error.details) : null),
        });
      } else {
        pushToast({
          type: 'error',
          title: 'Unexpected error',
          description: error?.message || String(error),
        });
      }
    },
    [pushToast],
  );

  useEffect(() => {
    document.documentElement.classList.toggle('light', theme === 'light');
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      localStorage.setItem(STORAGE_THEME, theme);
    } catch {
      /* private mode — theme simply won't persist */
    }
  }, [theme]);

  const toggleTheme = useCallback(
    () => setTheme((current) => (current === 'dark' ? 'light' : 'dark')),
    [],
  );

  /* ------------------------------------------------------------------ */
  /* Busy wrapper: sets a flag, toasts failures, never throws            */
  /* ------------------------------------------------------------------ */
  const run = useCallback(
    async (key, fn) => {
      setBusy((current) => ({ ...current, [key]: true }));
      try {
        return await fn();
      } catch (error) {
        notifyError(error);
        return null;
      } finally {
        setBusy((current) => ({ ...current, [key]: false }));
      }
    },
    [notifyError],
  );

  /* ------------------------------------------------------------------ */
  /* Session lifecycle                                                   */
  /* ------------------------------------------------------------------ */
  const clearDerived = useCallback(() => {
    setProfile(null);
    setAnalysis(null);
    setDecisions(EMPTY_DECISIONS);
    setPlan(null);
    setPreview(null);
    setExecution(null);
    setImbalance(null);
    setBalancing(DEFAULT_BALANCING);
    setConfusion(null);
    setFeatureSelection(null);
    setSelectedFeatures(null);
    setFeatureMeta(null);
  }, []);

  const persistSession = useCallback((datasetId) => {
    try {
      localStorage.setItem(STORAGE_SESSION, datasetId);
    } catch {
      /* ignore */
    }
  }, []);

  const forgetSession = useCallback(() => {
    try {
      localStorage.removeItem(STORAGE_SESSION);
    } catch {
      /* ignore */
    }
  }, []);

  const upload = useCallback(
    (file) =>
      run('upload', async () => {
        const result = await uploadDataset(file, {
          onProgress: (percent) => setBusy((c) => ({ ...c, uploadPercent: percent })),
        });
        clearDerived();
        setDataset(result);
        setConfig(null);
        setExecution(null);
        persistSession(result.dataset_id);
        pushToast({
          type: 'success',
          title: 'Dataset imported',
          description: `${result.filename} · ${result.rows} rows × ${result.columns} columns`,
        });
        return result;
      }),
    [run, clearDerived, persistSession, pushToast],
  );

  const configure = useCallback(
    (learningType, target) =>
      run('configure', async () => {
        const result = await api.post(`/api/dataset/${dataset.dataset_id}/configure`, {
          learning_type: learningType,
          target: learningType === 'supervised' ? target : null,
        });
        setConfig({
          learning_type: result.learning_type,
          target: result.target,
          task: result.task,
          feature_columns: result.feature_columns,
          target_kind: result.target_kind,
        });
        // Configuration drives every derived artefact — invalidate them all.
        clearDerived();
        setExecution(null); // a re-target invalidates any previous run
        return result;
      }),
    [dataset, run, clearDerived],
  );

  /* ------------------------------------------------------------------ */
  /* Derived data                                                        */
  /* ------------------------------------------------------------------ */
  const loadProfile = useCallback(
    (force = false) =>
      run('profile', async () => {
        if (profile && !force) return profile;
        const result = await api.get(`/api/dataset/${dataset.dataset_id}/profile`);
        setProfile(result);
        return result;
      }),
    [dataset, profile, run],
  );

  const loadAnalysis = useCallback(
    (force = false) =>
      run('analysis', async () => {
        if (analysis && !force) return analysis;
        const result = await api.get(`/api/dataset/${dataset.dataset_id}/analysis`);
        // Merge the decisions persisted server-side so the UI restores them.
        const merged = { ...EMPTY_DECISIONS, ...(result.decisions || {}) };
        result.features.forEach((feature) => {
          if (feature.decision && feature.decision.status !== 'target') {
            merged[feature.name] = feature.decision;
          }
        });
        setDecisions(merged);
        setAnalysis(result);
        return result;
      }),
    [dataset, analysis, run],
  );

  /* ------------------------------------------------------------------ */
  /* Class balancing (SMOTE)                                             */
  /* ------------------------------------------------------------------ */

  /** Detect an imbalanced classification target + SMOTE eligibility. */
  const loadImbalance = useCallback(
    (force = false) =>
      run('imbalance', async () => {
        if (imbalance && !force) return imbalance;
        const result = await api.get(`/api/dataset/${dataset.dataset_id}/imbalance`);
        setImbalance(result);
        return result;
      }),
    [dataset, imbalance, run],
  );

  /** Patch the SMOTE configuration (does not invalidate the preview plan —
   *  balancing only materialises at execution time). */
  const updateBalancing = useCallback((patch) => {
    setBalancing((current) => ({ ...current, ...patch }));
  }, []);

  /* ------------------------------------------------------------------ */
  /* Decisions & plan                                                    */
  /* ------------------------------------------------------------------ */
  const setDecision = useCallback((feature, decision) => {
    setDecisions((current) => ({ ...current, [feature]: decision }));
    setPlan(null); // stale plan — must be re-synced before preview/execute
  }, []);

  const resetDecision = useCallback((feature) => {
    setDecisions((current) => {
      const next = { ...current };
      delete next[feature];
      return next;
    });
    setPlan(null);
  }, []);

  const resetAllDecisions = useCallback(() => {
    setDecisions(EMPTY_DECISIONS);
    setPlan(null);
  }, []);

  const setOption = useCallback((key, value) => {
    setOptions((current) => ({ ...current, [key]: value }));
    setPlan(null);
  }, []);

  /** Push the local decisions to the server and cache the compiled plan. */
  const syncPlan = useCallback(
    (extra = {}) =>
      run('plan', async () => {
        const payload = {
          decisions: Object.entries(decisions).map(([feature, decision]) => ({
            feature,
            action: decision.action,
            params: decision.params || {},
          })),
          drop_duplicates: options.drop_duplicates,
          drop_missing_target: options.drop_missing_target,
          balancing,
          ...extra,
        };
        const result = await api.post(`/api/dataset/${dataset.dataset_id}/plan`, payload);
        setPlan(result);
        return result;
      }),
    [dataset, decisions, options, balancing, run],
  );

  const loadPreview = useCallback(
    async () => {
      const synced = await syncPlan();
      if (!synced) return null;
      return run('preview', async () => {
        const result = await api.get(`/api/dataset/${dataset.dataset_id}/preview?rows=12`);
        setPreview(result);
        return result;
      });
    },
    [syncPlan, run, dataset],
  );

  /* ------------------------------------------------------------------ */
  /* Execution                                                           */
  /* ------------------------------------------------------------------ */
  const executePipeline = useCallback(
    () =>
      run('execute', async () => {
        const payload = {
          decisions: Object.entries(decisions).map(([feature, decision]) => ({
            feature,
            action: decision.action,
            params: decision.params || {},
          })),
          drop_duplicates: options.drop_duplicates,
          drop_missing_target: options.drop_missing_target,
          balancing,
        };
        const result = await api.post(`/api/dataset/${dataset.dataset_id}/execute`, payload);
        setExecution(result);
        setConfusion(result.confusion || null);
        setPlan((current) => current || null);
        const smote = result.smote;
        const smotePart = smote?.applied
          ? ` · SMOTE +${smote.synthetic_rows} synthetic rows (${smote.method}, train split only)`
          : '';
        pushToast({
          type: 'success',
          title: smote?.applied ? 'Pipeline executed · SMOTE applied' : 'Pipeline executed',
          description: `${result.rows_in} → ${result.rows_out} rows · ${result.columns_in} → ${result.columns_out} columns${smotePart}`,
        });
        return result;
      }),
    [dataset, decisions, options, balancing, run, pushToast],
  );

  const downloadClean = useCallback(
    (format = 'csv') =>
      run('download', async () => {
        const name = await downloadFile(
          `/api/dataset/${dataset.dataset_id}/download?format=${format}`,
          `clean_dataset.${format === 'xlsx' ? 'xlsx' : 'csv'}`,
        );
        pushToast({ type: 'success', title: 'Download started', description: name });
        return name;
      }),
    [dataset, run, pushToast],
  );

  const downloadReport = useCallback(
    () =>
      run('report', async () => {
        const name = await downloadFile(
          `/api/dataset/${dataset.dataset_id}/report`,
          'preprocessing_report.xlsx',
        );
        pushToast({
          type: 'success',
          title: 'Report generated',
          description: `${name} — stats, anomalies and transformations`,
        });
        return name;
      }),
    [dataset, run, pushToast],
  );

  /* ------------------------------------------------------------------ */
  /* Feature selection (step 4)                                          */
  /* ------------------------------------------------------------------ */

  /** Column inventory + rich preview of the target chosen on wizard step 1. */
  const loadFeatureMeta = useCallback(
    (target = null) =>
      run('fsMeta', async () => {
        const query = target ? `?target=${encodeURIComponent(target)}` : '';
        const result = await api.get(
          `/api/dataset/${dataset.dataset_id}/feature-selection/meta${query}`,
        );
        setFeatureMeta(result);
        return result;
      }),
    [dataset, run],
  );

  /** Run filter / wrapper / embedded against the chosen target. */
  const runFeatureSelection = useCallback(
    (payload) =>
      run('fsRun', async () => {
        const result = await api.post(
          `/api/dataset/${dataset.dataset_id}/feature-selection/run`,
          payload,
        );
        setFeatureSelection(result);
        // The server drops any previous keep-list with the new run — mirror it.
        setSelectedFeatures(null);
        return result;
      }),
    [dataset, run],
  );

  /** Persist the keep-list produced by the last run (enables the download). */
  const applyFeatureSelection = useCallback(
    (features) =>
      run('fsApply', async () => {
        const result = await api.post(
          `/api/dataset/${dataset.dataset_id}/feature-selection/apply`,
          { features },
        );
        setSelectedFeatures(result.selected_features);
        return result;
      }),
    [dataset, run],
  );

  /** Download the pruned dataset (kept features + target) as CSV / XLSX. */
  const downloadFeatureSelected = useCallback(
    (format = 'csv') =>
      run('fsDownload', async () => {
        const name = await downloadFile(
          `/api/dataset/${dataset.dataset_id}/feature-selection/download?format=${format}`,
          `selected_dataset.${format === 'xlsx' ? 'xlsx' : 'csv'}`,
        );
        pushToast({ type: 'success', title: 'Download started', description: name });
        return name;
      }),
    [dataset, run, pushToast],
  );

  const closeSession = useCallback(
    (deleteRemote = true) =>
      run('close', async () => {
        if (deleteRemote && dataset) {
          try {
            await api.del(`/api/dataset/${dataset.dataset_id}`);
          } catch (error) {
            // The session may already have expired — that is fine.
            if (!(error instanceof ApiError) || error.status !== 404) throw error;
          }
        }
        forgetSession();
        setDataset(null);
        setConfig(null);
        clearDerived();
        return true;
      }),
    [dataset, run, forgetSession, clearDerived],
  );

  /* ------------------------------------------------------------------ */
  /* Restore an existing session after a refresh / deep link              */
  /* ------------------------------------------------------------------ */
  useEffect(() => {
    if (restoreStarted.current) return;
    restoreStarted.current = true;

    const sessionId =
      typeof localStorage !== 'undefined' ? localStorage.getItem(STORAGE_SESSION) : null;
    if (!sessionId) {
      setRestoring(false);
      return;
    }

    (async () => {
      try {
        const state = await api.get(`/api/dataset/${sessionId}`);
        setDataset({
          dataset_id: state.dataset_id,
          filename: state.filename,
          rows: state.rows,
          columns: state.columns,
          memory_mb: state.memory_mb,
          column_names: state.column_names,
          column_kinds: state.column_kinds,
        });
        if (state.configured) {
          setConfig({
            learning_type: state.learning_type,
            target: state.target,
            task: state.task || null,
            feature_columns: state.column_names.filter((name) => name !== state.target),
          });
        }
        setDecisions(state.decisions || EMPTY_DECISIONS);
        // `options` may carry the nested SMOTE config — keep it in its own state.
        const { balancing: savedBalancing, ...restOptions } = state.options || {};
        setOptions({ ...DEFAULT_OPTIONS, ...restOptions });
        if (savedBalancing) {
          setBalancing({ ...DEFAULT_BALANCING, ...savedBalancing });
        }
        setExecution(state.execution || null);
        // Restored like `balancing`: the matrix persists server-side with the run.
        setConfusion(state.execution?.confusion || null);
        // Feature selection (step 4) — restores the wizard to its last step.
        setFeatureSelection(state.feature_selection || null);
        setSelectedFeatures(state.selected_features || null);
      } catch (error) {
        if (error instanceof ApiError && (error.status === 404 || error.code === 'not_found')) {
          forgetSession();
        } else if (!(error instanceof ApiError) || error.status !== 0) {
          notifyError(error);
        }
      } finally {
        setRestoring(false);
      }
    })();
  }, [forgetSession, notifyError]);

  const value = useMemo(
    () => ({
      // --- data --- //
      dataset,
      config,
      profile,
      analysis,
      decisions,
      options,
      balancing,
      imbalance,
      plan,
      preview,
      execution,
      confusion,
      featureSelection,
      selectedFeatures,
      featureMeta,
      // --- ui --- //
      busy,
      restoring,
      toasts,
      theme,
      isConfigured: Boolean(dataset && config),
      // --- actions --- //
      upload,
      configure,
      loadProfile,
      loadAnalysis,
      loadImbalance,
      updateBalancing,
      setDecision,
      resetDecision,
      resetAllDecisions,
      setOption,
      syncPlan,
      loadPreview,
      executePipeline,
      downloadClean,
      downloadReport,
      loadFeatureMeta,
      runFeatureSelection,
      applyFeatureSelection,
      downloadFeatureSelected,
      closeSession,
      pushToast,
      dismissToast,
      notifyError,
      toggleTheme,
    }),
    [
      dataset,
      config,
      profile,
      analysis,
      decisions,
      options,
      balancing,
      imbalance,
      plan,
      preview,
      execution,
      confusion,
      featureSelection,
      selectedFeatures,
      featureMeta,
      busy,
      restoring,
      toasts,
      theme,
      upload,
      configure,
      loadProfile,
      loadAnalysis,
      loadImbalance,
      updateBalancing,
      setDecision,
      resetDecision,
      resetAllDecisions,
      setOption,
      syncPlan,
      loadPreview,
      executePipeline,
      downloadClean,
      downloadReport,
      loadFeatureMeta,
      runFeatureSelection,
      applyFeatureSelection,
      downloadFeatureSelected,
      closeSession,
      pushToast,
      dismissToast,
      notifyError,
      toggleTheme,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp() {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useApp() must be used inside <AppProvider>.');
  }
  return context;
}
