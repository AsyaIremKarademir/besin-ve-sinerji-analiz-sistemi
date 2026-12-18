import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { ChatProvider } from '@/api/chat-context';
import { ConnectionProvider } from '@/api/connection-context';
import { ProfileProvider } from '@/api/profile-context';
import { usePalette } from '@/theme';

export default function RootLayout() {
  const p = usePalette();
  return (
    <ConnectionProvider>
      <ProfileProvider>
        <ChatProvider>
          <StatusBar style="dark" />
          <Stack
            screenOptions={{
              headerStyle: { backgroundColor: p.lemon },
              headerTintColor: p.onLemon,
              headerTitleStyle: { fontWeight: '800' },
              contentStyle: { backgroundColor: p.ground },
            }}>
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="baglanti" options={{ title: 'Bilgisayara bağlan' }} />
            <Stack.Screen name="profil" options={{ title: 'Profil' }} />
            <Stack.Screen name="tara" options={{ title: 'Etiketi tara' }} />
            <Stack.Screen name="sonuc" options={{ title: 'Sonuç' }} />
          </Stack>
        </ChatProvider>
      </ProfileProvider>
    </ConnectionProvider>
  );
}
