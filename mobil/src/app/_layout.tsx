import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { ConnectionProvider } from '@/api/connection-context';
import { usePalette } from '@/theme';

export default function RootLayout() {
  const p = usePalette();
  return (
    <ConnectionProvider>
      <StatusBar style="dark" />
      <Stack
        screenOptions={{
          headerStyle: { backgroundColor: p.lemon },
          headerTintColor: p.onLemon,
          headerTitleStyle: { fontWeight: '800' },
          contentStyle: { backgroundColor: p.ground },
        }}>
        <Stack.Screen name="index" options={{ title: 'Besin ve Sinerji' }} />
        <Stack.Screen name="baglanti" options={{ title: 'Bilgisayara bağlan' }} />
      </Stack>
    </ConnectionProvider>
  );
}
