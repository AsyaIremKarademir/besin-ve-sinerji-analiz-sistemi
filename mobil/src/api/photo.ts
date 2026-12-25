import { ImageManipulator, type ImageRef, SaveFormat } from 'expo-image-manipulator';

import { ApiError } from '@/core/errors';

const MAX_SIDE = 2200;
const CLEAR_SIDE = 1200;
const MAX_ENLARGE = 3;
const MIN_WIDTH = 60;
const MIN_HEIGHT = 12;
const JPEG_QUALITY = 0.88;

export function targetWidth(width: number, height: number): number {
  const side = Math.max(width, height);
  const scale = Math.max(1, Math.min(MAX_ENLARGE, CLEAR_SIDE / side));
  return Math.round(width * Math.min(scale, MAX_SIDE / side));
}

async function opened(uri: string): Promise<ImageRef> {
  try {
    return await ImageManipulator.manipulate(uri, { maxWidth: MAX_SIDE, maxHeight: MAX_SIDE }).renderAsync();
  } catch (e) {
    console.warn('Fotoğraf açılamadı', String(e));
    throw new ApiError('Bu fotoğraf açılamadı. Başka bir fotoğraf seç.', 422);
  }
}

export async function photoForReading(uri: string): Promise<string> {
  let image = await opened(uri);
  if (image.width < MIN_WIDTH || image.height < MIN_HEIGHT)
    throw new ApiError('Bu görüntü bir etiket için çok küçük. Yazının tamamı görünen bir fotoğraf seç.', 422);
  const width = targetWidth(image.width, image.height);
  if (width !== image.width) image = await ImageManipulator.manipulate(image).resize({ width }).renderAsync();
  const saved = await image.saveAsync({ format: SaveFormat.JPEG, compress: JPEG_QUALITY, base64: true });
  if (!saved.base64) throw new ApiError('Fotoğraf hazırlanamadı. Tekrar dene.', 422);
  return saved.base64.replace(/^data:[^,]*,/, '');
}
