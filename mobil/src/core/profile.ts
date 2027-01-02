import type { Allergy, ProfileInput } from '@/api/types';

import { number, round } from './format';
import { squeeze } from './normalize';

export const AGE_RANGE: [number, number] = [18, 120];
export const HEIGHT_CM_RANGE: [number, number] = [100, 250];
export const WEIGHT_KG_RANGE: [number, number] = [30, 300];

const DISPLAY_NAME_MAX_LENGTH = 50;
const HEALTH_CONTEXT_MAX_LENGTH = 200;
const ALLERGY_NOTE_MAX_LENGTH = 100;
const PREGNANCY_AGE_MAX = 50;
const BMI_PLAUSIBLE_RANGE = [12, 70];

export const SEX_LABELS = { female: 'Kadın', male: 'Erkek' };
export const LIFE_STAGE_LABELS = { none: 'Yok', pregnant: 'Gebe', lactating: 'Emziren' };
export const ACTIVITY_LABELS = {
  sedentary: 'Hareketsiz',
  low_active: 'Az hareketli',
  active: 'Hareketli',
  very_active: 'Çok hareketli',
};
export const ACTIVITY_EXAMPLES: Record<string, string> = {
  sedentary: 'Günlük işler: yaklaşık 30 dk yürüyüş ve 90 dk hafif-orta ev işi',
  low_active: 'Günlük işlere ek olarak 60–80 dk tempolu yürüyüş (5–7 km/sa)',
  active: 'Günlük işlere ek olarak 30–50 dk yürüyüş, 45 dk orta tempo bisiklet ve 40 dk çiftler tenisi',
  very_active: 'Günlük işlere ek olarak 45 dk bisiklet, 25 dk koşu (10 km/sa) ve 60 dk çiftler tenisi',
};
export const DIET_LABELS = {
  omnivore: 'Karma (her şey)',
  vegetarian: 'Vejetaryen',
  vegan: 'Vegan',
  pescatarian: 'Pesketaryen',
};
export const GOAL_LABELS = {
  general: 'Genel bilgi',
  maintain: 'Kiloyu korumak',
  lose: 'Kilo vermek',
  gain: 'Kilo almak',
};
export const ALLERGEN_LABELS = {
  gluten: 'gluten',
  milk: 'süt proteini',
  lactose: 'laktoz',
  egg: 'yumurta',
  peanut: 'yer fıstığı',
  tree_nut: 'sert kabuklu yemiş',
  soy: 'soya',
  fish: 'balık',
  shellfish: 'kabuklu deniz ürünü',
  sesame: 'susam',
  mustard: 'hardal',
  celery: 'kereviz',
  sulfite: 'sülfit',
};
const ALLERGY_KINDS = ['allergy', 'intolerance'];

type Errors = Record<string, string>;
export type Checked = { profile: ProfileInput; errors: Errors; warnings: string[] };

const length = (text: string) => [...text].length;
const known = (labels: object, code: string) => Object.hasOwn(labels, code);
const cleanText = (text: string | null) => squeeze(text ?? '') || null;

function checkChoice(errors: Errors, field: string, labels: object, value: string, label: string) {
  if (!known(labels, value)) errors[field] = `Geçersiz ${label}: '${value}'.`;
}

function checkRange(errors: Errors, field: string, value: number, [low, high]: number[], unit: string, label: string) {
  if (!Number.isFinite(value)) errors[field] = `${label} sayı olmalıdır.`;
  else if (value < low || value > high) errors[field] = `${label} ${low}–${high} ${unit} arasında olmalıdır.`;
}

function checkAllergies(errors: Errors, allergies: Allergy[]): Allergy[] {
  const items = new Map<string, Allergy>();
  for (const entry of allergies) {
    const note = cleanText(entry.note);
    if (!known(ALLERGEN_LABELS, entry.allergen)) errors.allergies = `Tanınmayan alerjen: '${entry.allergen}'.`;
    else if (!ALLERGY_KINDS.includes(entry.kind)) errors.allergies = `Geçersiz alerji türü: '${entry.kind}'.`;
    else if (note && length(note) > ALLERGY_NOTE_MAX_LENGTH)
      errors.allergies = `Alerji notu en fazla ${ALLERGY_NOTE_MAX_LENGTH} karakter olabilir.`;
    if (errors.allergies) return [];
    if (!items.has(entry.allergen)) items.set(entry.allergen, { ...entry, note });
  }
  return [...items.values()];
}

export function bmi(weightKg: number, heightCm: number): number {
  const meters = heightCm / 100;
  return weightKg / (meters * meters);
}

export function validateProfile(input: ProfileInput): Checked {
  const errors: Errors = {};
  const warnings: string[] = [];
  const { age, sex, life_stage: stage, height_cm: height, weight_kg: weight } = input;

  if (!Number.isInteger(age)) errors.age = 'Yaş tam sayı olmalıdır.';
  else if (age < AGE_RANGE[0] || age > AGE_RANGE[1])
    errors.age = `Sistem ${AGE_RANGE[0]}–${AGE_RANGE[1]} yaş arasındaki yetişkinler için tasarlanmıştır.`;

  checkChoice(errors, 'sex', SEX_LABELS, sex, 'cinsiyet');
  checkChoice(errors, 'life_stage', LIFE_STAGE_LABELS, stage, 'gebelik/emzirme durumu');
  checkChoice(errors, 'activity_level', ACTIVITY_LABELS, input.activity_level, 'aktivite düzeyi');
  checkChoice(errors, 'diet_pattern', DIET_LABELS, input.diet_pattern, 'beslenme biçimi');
  checkChoice(errors, 'goal', GOAL_LABELS, input.goal, 'hedef');

  if (height >= 1 && height <= 2.5) errors.height_cm = 'Boy santimetre olarak girilmelidir (ör. 1,65 m yerine 165).';
  else checkRange(errors, 'height_cm', height, HEIGHT_CM_RANGE, 'cm', 'Boy');
  checkRange(errors, 'weight_kg', weight, WEIGHT_KG_RANGE, 'kg', 'Kilo');
  const measured = !errors.height_cm && !errors.weight_kg;

  const displayName = cleanText(input.display_name);
  if (displayName && length(displayName) > DISPLAY_NAME_MAX_LENGTH)
    errors.display_name = `Ad en fazla ${DISPLAY_NAME_MAX_LENGTH} karakter olabilir.`;
  const healthContext = cleanText(input.health_context);
  if (healthContext && length(healthContext) > HEALTH_CONTEXT_MAX_LENGTH)
    errors.health_context = `Sağlık notu en fazla ${HEALTH_CONTEXT_MAX_LENGTH} karakter olabilir.`;
  const allergies = checkAllergies(errors, input.allergies);

  if (stage === 'pregnant' || stage === 'lactating') {
    if (sex === 'male') errors.life_stage = 'Gebelik ve emzirme yalnızca kadın profilinde seçilebilir.';
    else if (!errors.age && age > PREGNANCY_AGE_MAX)
      errors.life_stage = `Gebelik ve emzirme için referans değerler ${PREGNANCY_AGE_MAX} yaşa kadar tanımlıdır.`;
  }
  if (measured) {
    const value = bmi(weight, height);
    if (value < BMI_PLAUSIBLE_RANGE[0] || value > BMI_PLAUSIBLE_RANGE[1])
      errors.weight_kg = 'Boy ve kilo birlikte olağan dışı bir değer veriyor; lütfen birimleri kontrol edin.';
  }

  if (stage === 'pregnant') {
    warnings.push(
      'Gebelikte enerji gereksinimi trimestere göre değişir; enerji tahmini yalnızca yaklaşık bilgi verir.',
    );
    if (input.goal === 'lose') warnings.push('Gebelikte kilo verme hedefi için mutlaka hekime danışılmalıdır.');
  }
  if (stage === 'lactating')
    warnings.push('Emzirme döneminde enerji gereksinimi artar; enerji tahmini yalnızca yaklaşık bilgi verir.');
  if (healthContext)
    warnings.push(
      'Sağlık notu tek başına uyarı üretmez; uyarı almak için sağlık durumunu listeden seç. ' +
        'Sistem tanı veya tedavi önerisi vermez.',
    );

  const profile = {
    ...input,
    display_name: displayName,
    health_context: healthContext,
    allergies,
    conditions: [...new Set(input.conditions)],
  };
  return { profile, errors, warnings };
}

const SEX_CONSTANTS: Record<string, number> = { male: 5, female: -161 };
const PAL_RANGES: Record<string, [number, number]> = {
  sedentary: [1.0, 1.53],
  low_active: [1.53, 1.68],
  active: [1.68, 1.85],
  very_active: [1.85, 2.5],
};

const ENERGY_SOURCE_IDS = [3, 16];
const LOSE_SOURCE_ID = 54;
const GAIN_SOURCE_ID = 55;
const LOSE_KCAL = 500;
const GAIN_KCAL = [300, 500];
const LOSE_FLOORS: Record<string, [number, number]> = { female: [1200, 1500], male: [1500, 1800] };
const UNDERWEIGHT_BMI = 18.5;

export type EnergyEstimate = { kcal_min: number; kcal_max: number; bmr: number; notes: string[] };
type GoalRange = { low: number; high: number; note: string; sourceIds: number[] };

function goalRange(profile: ProfileInput, low: number, high: number): GoalRange {
  const need = `Kilonu korumak için tahmini ihtiyacın ${number(low, 0)}–${number(high, 0)} kcal`;
  const same = (note: string) => ({ low, high, note, sourceIds: [] });
  if (profile.goal !== 'lose' && profile.goal !== 'gain')
    return same('Bu aralık şu anki kilonu korumak için gereken tahmini enerjidir.');
  if (profile.life_stage !== 'none')
    return same('Gebelik ve emzirme döneminde kilo hedefine göre kalori değiştirilmedi; hekimine danış.');
  if (profile.goal === 'gain') {
    const [less, more] = GAIN_KCAL;
    const note = `${need}; kilo alma hedefin için günde ${less}–${more} kcal eklendi [${GAIN_SOURCE_ID}].`;
    return { low: low + less, high: high + more, note, sourceIds: [GAIN_SOURCE_ID] };
  }
  if (bmi(profile.weight_kg, profile.height_cm) < UNDERWEIGHT_BMI)
    return same('Boyuna göre kilon düşük olduğu için kalori azaltılmadı; kilo vermeden önce diyetisyene danış.');
  const [floorLow, floorHigh] = LOSE_FLOORS[profile.sex];
  return {
    low: Math.max(low - LOSE_KCAL, Math.min(low, floorLow)),
    high: Math.max(high - LOSE_KCAL, Math.min(high, floorHigh)),
    note:
      `${need}; kilo verme hedefin için günde ${LOSE_KCAL} kcal'ye kadar azaltıldı, ` +
      `${number(floorLow, 0)}–${number(floorHigh, 0)} kcal aralığının altına inilmedi [${LOSE_SOURCE_ID}].`,
    sourceIds: [LOSE_SOURCE_ID],
  };
}

function energyRange(profile: ProfileInput): GoalRange & { bmr: number } {
  const bmr = 10 * profile.weight_kg + 6.25 * profile.height_cm - 5 * profile.age + SEX_CONSTANTS[profile.sex];
  const [palMin, palMax] = PAL_RANGES[profile.activity_level];
  return { bmr, ...goalRange(profile, round(bmr * palMin), round(bmr * palMax)) };
}

export const energySourceIds = (profile: ProfileInput) => [...ENERGY_SOURCE_IDS, ...energyRange(profile).sourceIds];

export function estimateEnergy(profile: ProfileInput): EnergyEstimate {
  const { bmr, low, high, note, sourceIds } = energyRange(profile);
  const notes = [
    'Bazal metabolizma Mifflin–St Jeor denklemiyle tahmin edildi; ölçülmüş bir değer değildir.',
    'Aktivite aralığı Health Canada/NASEM fiziksel aktivite düzeyi (PAL) kategorilerinden alındı.',
    note,
    'Kişisel bir beslenme planı için diyetisyene danışılmalıdır.',
  ];
  if (sourceIds.length && profile.conditions.length)
    notes.push('Seçtiğin sağlık durumu varken kalorini değiştirmeden önce hekimine veya diyetisyenine danış.');
  if (profile.life_stage === 'pregnant')
    notes.push('Gebeliğin 2. ve 3. trimesterinde gereksinim bu aralığın üzerindedir; değer eksik tahmin edilebilir.');
  if (profile.life_stage === 'lactating')
    notes.push('Emzirme döneminde gereksinim bu aralığın üzerindedir; değer eksik tahmin edilebilir.');
  return { kcal_min: low, kcal_max: high, bmr: round(bmr, 1), notes };
}
