import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { useProfiles } from '@/api/profile-context';
import { Button, Notice } from '@/ui';

export function NoProfile({ text }: { text: string }) {
  const { error, reload } = useProfiles();
  return (
    <View style={styles.page}>
      {error ? <Notice tone="error">{error}</Notice> : <Notice>{text}</Notice>}
      {error ? (
        <Button title="Tekrar dene" kind="secondary" onPress={reload} />
      ) : (
        <Button title="Profil oluştur" onPress={() => router.push('/profil')} />
      )}
    </View>
  );
}

const styles = StyleSheet.create({ page: { padding: 20, gap: 12 } });
