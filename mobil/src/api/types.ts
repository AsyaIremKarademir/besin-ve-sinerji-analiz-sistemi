export type Option = { code: string; name: string };

export type Condition = Option & { kind: string; summary: string };

export type Options = {
  sexes: Option[];
  life_stages: Option[];
  activity_levels: (Option & { example: string })[];
  diet_patterns: Option[];
  goals: Option[];
  allergens: Option[];
  conditions: Condition[];
  ranges: { age: [number, number]; height_cm: [number, number]; weight_kg: [number, number] };
};

export type Allergy = { allergen: string; kind: 'allergy' | 'intolerance'; note: string | null };

export type ProfileInput = {
  display_name: string | null;
  age: number;
  sex: string;
  life_stage: string;
  height_cm: number;
  weight_kg: number;
  activity_level: string;
  diet_pattern: string;
  goal: string;
  health_context: string | null;
  conditions: string[];
  allergies: Allergy[];
};

export type Profile = ProfileInput & { id: number };

export type SavedProfile = { profile: Profile; warnings: string[] };

export type ReadResult = { text: string; has_unreadable: boolean; requests_left: number };

export type Warning = {
  kind: string;
  severity: 'high' | 'medium' | 'low' | 'info';
  message: string;
  ingredients: string[];
  source_ids: number[];
};

export type Finding = {
  name: string;
  status: string;
  status_label: string;
  description: string;
  reasons: Warning[];
  trace: boolean;
  explained_by_ai: boolean;
};

export type LabelResult = {
  verdict: string;
  verdict_label: string;
  verdict_text: string;
  personalized: boolean;
  note_conditions: string[];
  findings: Finding[];
  warnings: Warning[];
  favors: Warning[];
  unknown_count: number;
  unasked: string[];
  unchecked_nutrients: string[];
  sources: { id: number; citation: string; url: string | null }[];
  safety_note: string;
  requests_left?: number;
};
