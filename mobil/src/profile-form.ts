import type { Options, Profile, ProfileInput } from '@/api/types';

export type FormState = {
  display_name: string;
  age: string;
  sex: string;
  life_stage: string;
  height_cm: string;
  weight_kg: string;
  activity_level: string;
  diet_pattern: string;
  goal: string;
  health_context: string;
  conditions: string[];
  allergies: string[];
  intolerances: string[];
};

export function emptyForm(): FormState {
  return {
    display_name: '',
    age: '',
    sex: 'female',
    life_stage: 'none',
    height_cm: '',
    weight_kg: '',
    activity_level: 'low_active',
    diet_pattern: 'omnivore',
    goal: 'general',
    health_context: '',
    conditions: [],
    allergies: [],
    intolerances: [],
  };
}

export function formFrom(profile: Profile): FormState {
  return {
    display_name: profile.display_name ?? '',
    age: String(profile.age),
    sex: profile.sex,
    life_stage: profile.life_stage,
    height_cm: String(profile.height_cm).replace('.', ','),
    weight_kg: String(profile.weight_kg).replace('.', ','),
    activity_level: profile.activity_level,
    diet_pattern: profile.diet_pattern,
    goal: profile.goal,
    health_context: profile.health_context ?? '',
    conditions: profile.conditions,
    allergies: profile.allergies.filter((a) => a.kind === 'allergy').map((a) => a.allergen),
    intolerances: profile.allergies.filter((a) => a.kind === 'intolerance').map((a) => a.allergen),
  };
}

function parse(text: string): number | null {
  const value = Number(text.trim().replace(',', '.'));
  return text.trim() && Number.isFinite(value) ? value : null;
}

const NUMBER_FIELDS = [
  ['age', 'Yaş', 'yıl'],
  ['height_cm', 'Boy', 'cm'],
  ['weight_kg', 'Kilo', 'kg'],
] as const;

export function toInput(form: FormState, options: Options): { input: ProfileInput } | { error: string } {
  const numbers: Record<string, number> = {};
  for (const [field, label, unit] of NUMBER_FIELDS) {
    const value = parse(form[field]);
    const [low, high] = options.ranges[field];
    if (value === null) return { error: `${label} alanına bir sayı yaz.` };
    if (value < low || value > high) return { error: `${label} ${low} ile ${high} ${unit} arasında olmalı.` };
    if (field === 'age' && !Number.isInteger(value)) return { error: 'Yaşı tam sayı olarak yaz.' };
    numbers[field] = value;
  }
  return {
    input: {
      display_name: form.display_name.trim() || null,
      age: numbers.age,
      sex: form.sex,
      life_stage: form.sex === 'female' ? form.life_stage : 'none',
      height_cm: numbers.height_cm,
      weight_kg: numbers.weight_kg,
      activity_level: form.activity_level,
      diet_pattern: form.diet_pattern,
      goal: form.goal,
      health_context: form.health_context.trim() || null,
      conditions: form.conditions,
      allergies: [
        ...form.allergies.map((allergen) => ({ allergen, kind: 'allergy' as const, note: null })),
        ...form.intolerances
          .filter((a) => !form.allergies.includes(a))
          .map((allergen) => ({ allergen, kind: 'intolerance' as const, note: null })),
      ],
    },
  };
}

export function toggle(list: string[], code: string): string[] {
  return list.includes(code) ? list.filter((c) => c !== code) : [...list, code];
}

export function profileName(profile: Profile): string {
  return profile.display_name || `Profil ${profile.id}`;
}
