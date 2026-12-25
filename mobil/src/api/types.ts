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
  disclaimer: string;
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

export type Profile = ProfileInput & { id: number; note_conditions: string[] };

export type SavedProfile = { profile: Profile; warnings: string[] };

export type ReadResult = { text: string; has_unreadable: boolean; requests_left: number };

export type Warning = {
  kind: string;
  severity: 'high' | 'medium' | 'low' | 'info' | 'good';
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

export type NutrientRow = {
  name: string;
  value: string;
  percent: number | null;
  percent_text: string;
  tone: '' | 'warn' | 'full';
  missing: boolean;
};

export type Macro = { code: string; name: string; percent: number; position: string | null };

export type Pair = {
  direction: string;
  link: string;
  first: { main: string; note: string };
  second: { main: string; note: string };
  text: string;
  evidence: string;
  source_ids: number[];
};

export type MealCardData = {
  meal_time: string;
  food_count: number;
  total_g: number;
  kcal: number | null;
  percent_of_need: number | null;
  foods: { name: string; grams: number; estimated: boolean; kcal: number | null; share: number | null }[];
  alerts: string[];
  hints: string[];
  macros: Macro[];
  top: NutrientRow[];
  partial: boolean;
  pairs: Pair[];
  context: string[];
};

export type MealReply = {
  text: string;
  card: MealCardData | null;
  saved: boolean;
  breakdown?: {
    name: string;
    unit: string;
    total: number;
    percent: number | null;
    foods: { name: string; value: number | null }[];
  }[];
  nutrients?: {
    name: string;
    amount: number | null;
    unit: string;
    target: number | null;
    percent: number | null;
    data: string;
  }[];
  details?: string;
};

export type MealSlot = {
  code: string;
  name: string;
  meal_count: number;
  kcal: number;
  foods: { name: string; grams: number | null }[];
};

export type MealLogData = { meal_count: number; kcal: number; slots: MealSlot[]; has_unsaved: boolean };

export type WeekData = {
  start: string;
  is_current: boolean;
  weeks: { start: string; label: string }[];
  meal_count: number;
  logged_days: number;
  kcal_total: number;
  kcal_average: number;
  need: { min: number; max: number } | null;
  days: { name: string; date: string; is_today: boolean; meal_count: number; kcal: number; slots: MealSlot[] }[];
  nutrients: { name: string; total: string; average: string; percent: number; tone: '' | 'warn' | 'full' }[];
  partial: boolean;
};

export type DayData = {
  log: MealLogData;
  meal_count: number;
  kcal: number;
  need: { min: number; max: number } | null;
  gauge: { kcal: number; state: string } | null;
  macros: Macro[];
  nutrients: NutrientRow[];
  partial: boolean;
  gaps: {
    name: string;
    text: string;
    percent: number;
    foods: { name: string; portion: string; percent: number; gain: string; half: string; also: string | null }[];
  }[];
  all_met: boolean;
  notes: string[];
};

export type HistoryEntry = {
  id: number;
  day: string;
  time: string;
  meal_time: string;
  text: string;
  card: MealCardData | null;
  details: string | null;
};

export type ProfileDetails = {
  energy: { kcal_min: number; kcal_max: number; bmr: number; notes: string[] };
  conditions: {
    items: { name: string; summary: string; sources: { title: string; url: string | null }[] }[];
    note: string | null;
  };
};

export type FactTone = 'lemon' | 'lentil' | 'leaf' | 'plum' | 'cream' | 'sky' | 'rose';

export type Fact = {
  tone: FactTone;
  art: string[];
  title: string;
  text: string;
  figure: { value: string; unit: string; label: string; food: string } | null;
  compare: { food: string; amount: string; share: number }[] | null;
  source: string;
  url: string;
};

export type FactsData = { slides: Fact[]; drawings: Record<string, string> };
