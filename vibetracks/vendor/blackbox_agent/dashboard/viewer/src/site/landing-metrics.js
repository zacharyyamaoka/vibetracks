import { makeModel } from '../components/bb-headliner.model.js';

const DIRECTIONS = { '<': 'lower', '<=': 'lower', '>': 'higher', '>=': 'higher' };
const gateValue = (row, id) => row?.gate_results?.[id]?.worst;

/** Per-solution readings from the fold. Boolean gates and run-only diagnostics have no comparable series here. */
export function progressMetrics(state) {
  const metrics = [{ id: '', label: state.objective?.label || state.objective?.name || 'Objective' }];
  for (const gate of state.gates || []) {
    if (Object.hasOwn(DIRECTIONS, gate.op) && state.iterations?.some((row) => Number.isFinite(gateValue(row, gate.id)))) {
      metrics.push({ id: gate.id, label: `${gate.id} (worst task)`, gate });
    }
  }
  return metrics;
}

/** Use the stock Ticker for both the objective and measured gates. The solution's admissibility still belongs to the
 * frozen scorecard. Recalculate best markers for the selected metric, and keep the primary objective's holdout off it. */
export function progressState(state, metric) {
  if (!metric.gate) return state;
  const { id, label, gate } = metric;
  const project = (rows) => (rows || []).map((row) => ({
    ...row, objective: gateValue(row, id), holdout: null, verdict: null,
  }));
  const projected = {
    ...state,
    objective: {
      name: label, unit: gate.unit, direction: DIRECTIONS[gate.op], ruler: state.objective?.ruler,
      split: state.objective?.split ?? null,
      target: gate.op.endsWith('=') ? gate.threshold : null,
    },
    links: { ...state.links, objective: undefined },
    iterations: project(state.iterations),
    ablations: project(state.ablations),
  };
  const newBest = new Set(makeModel(projected).view('number', 'all').steps.map(({ s }) => s.id));
  for (const row of projected.iterations) if (newBest.has(row.id)) row.verdict = 'kept';
  return projected;
}

export function coversScoring(state, evidence) {
  return Boolean(evidence?.has3D
    && state.objective?.name
    && evidence.objectives.includes(state.objective.name)
    && (state.gates || []).every(({ id, op, threshold }) => evidence.gates.some((gate) => gate.id === id
      && (!op || op === gate.op)
      // Older folds encode boolean gate thresholds as 0 or 1. The run journal keeps the native boolean.
      && (threshold == null || Number(threshold) === Number(gate.threshold)))));
}
