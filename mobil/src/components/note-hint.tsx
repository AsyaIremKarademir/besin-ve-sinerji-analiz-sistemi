import { useProfiles } from '@/api/profile-context';
import { Notice } from '@/ui';

export function NoteHint() {
  const { profile } = useProfiles();
  if (!profile?.note_conditions?.length) return null;
  return (
    <Notice>
      Sağlık notunda şu durumlar geçiyor olabilir: {profile.note_conditions.join(', ')}. Uyarı almak için Profil
      sekmesinde “Profili düzenle”ye basıp listeden seç.
    </Notice>
  );
}
