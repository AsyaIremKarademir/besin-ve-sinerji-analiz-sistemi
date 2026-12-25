import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { ChatProvider } from '@/api/chat-context';
import { ConnectionProvider } from '@/api/connection-context';
import { ProfileProvider } from '@/api/profile-context';
import { FILL, usePalette } from '@/theme';

export default function RootLayout() {
  const p = usePalette();
  return (
    <ConnectionProvider>
      <ProfileProvider>
        <ChatProvider>
          <StatusBar style="light" />
          <Stack
            screenOptions={{
              headerStyle: { backgroundColor: p.ground },
              headerTintColor: p.ink,
              headerTitleStyle: { fontWeight: '800' },
              contentStyle: { backgroundColor: p.ground, backgroundImage: FILL.page },
            }}>
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="baglanti" options={{ title: 'Bilgisayara bağlan' }} />
            <Stack.Screen name="anahtar" options={{ title: 'Gemini anahtarı' }} />
            <Stack.Screen name="profil" options={{ title: 'Profil' }} />
            <Stack.Screen name="tara" options={{ title: 'Etiketi tara' }} />
            <Stack.Screen name="sonuc" options={{ title: 'Sonuç' }} />
          </Stack>
        </ChatProvider>
      </ProfileProvider>
    </ConnectionProvider>
  );
}
