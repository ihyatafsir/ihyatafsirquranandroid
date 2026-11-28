import rawWeights from './fingerPaceModelWeights.json';

export interface FingerPacePrediction {
  targetRate: number;
  playProb: number;
  seekProb: number;
}

interface WeightsPayload {
  model_name: string;
  rate_min: number;
  rate_max: number;
  x_mean: number[];
  x_std: number[];
  w1: number[][];
  b1: number[];
  w2: number[][];
  b2: number[];
  w3: number[][];
  b3: number[];
}

const W = rawWeights as WeightsPayload;

function sigmoid(z: number): number {
  const c = Math.max(-18, Math.min(18, z));
  return 1 / (1 + Math.exp(-c));
}

/**
 * Pure TypeScript mirror of `AynFingerPaceNet.kt` (`10 -> 32 -> 24 -> 3`, 1,219 params).
 * Used for parity tests and non-Android fallback inference (< 0.05 ms/frame).
 */
export function inferAynFingerPaceNet(features: number[]): FingerPacePrediction {
  const norm = new Array<number>(10);
  for (let i = 0; i < 10; i++) {
    norm[i] = (features[i] - W.x_mean[i]) / Math.max(W.x_std[i], 1e-4);
  }

  const h1 = new Array<number>(32);
  for (let r = 0; r < 32; r++) {
    let acc = W.b1[r];
    const row = W.w1[r];
    for (let c = 0; c < 10; c++) {
      acc += row[c] * norm[c];
    }
    h1[r] = Math.tanh(acc);
  }

  const h2 = new Array<number>(24);
  for (let r = 0; r < 24; r++) {
    let acc = W.b2[r];
    const row = W.w2[r];
    for (let c = 0; c < 32; c++) {
      acc += row[c] * h1[c];
    }
    h2[r] = Math.tanh(acc);
  }

  const out = new Array<number>(3);
  for (let r = 0; r < 3; r++) {
    let acc = W.b3[r];
    const row = W.w3[r];
    for (let c = 0; c < 24; c++) {
      acc += row[c] * h2[c];
    }
    out[r] = sigmoid(acc);
  }

  const targetRate = Math.max(
    W.rate_min,
    Math.min(W.rate_max, W.rate_min + out[0] * (W.rate_max - W.rate_min))
  );
  return {
    targetRate,
    playProb: out[1],
    seekProb: out[2],
  };
}
