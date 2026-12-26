/** What the server sends about our own small models (spine/gateway/own_models.py). */

export interface Readiness {
  task: string;
  approved_examples: number;
  businesses: number;
  ready: boolean;
  needed: number;
  live_model: string | null;
}

export interface TrainingSet {
  id: string;
  task: string;
  train_count: number;
  holdout_count: number;
  businesses: number;
  train_key: string;
  holdout_key: string;
  built_at?: string;
}

export interface Model {
  id: string;
  task: string;
  provider: string;
  model: string;
  training_set_id: string;
  status: string;
  pass_rate: number | null;
  checked: number | null;
  promoted_at: string | null;
}

export interface Models {
  items: Model[];
  pass_rate_needed: number;
  providers: string[];
}
