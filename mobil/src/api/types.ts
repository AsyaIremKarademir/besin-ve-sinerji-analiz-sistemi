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
