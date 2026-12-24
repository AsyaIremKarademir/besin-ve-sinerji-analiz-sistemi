import Ionicons from '@expo/vector-icons/Ionicons';
import { Redirect, router } from 'expo-router';
import { Tabs } from 'expo-router/js-tabs';
import type { ComponentProps } from 'react';
import { ActivityIndicator, type ColorValue, Pressable, Text } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import { profileName } from '@/profile-form';
import { FILL, usePalette } from '@/theme';

type Icon = ComponentProps<typeof Ionicons>['name'];

function icon(name: Icon) {
  function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    return <Ionicons name={name} color={color as string} size={size} />;
  }
  return TabIcon;
}

function ProfileButton() {
  const p = usePalette();
  const { profile } = useProfiles();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel="Profil sekmesine git"
      onPress={() => router.navigate('/profilim')}
      hitSlop={8}
      style={{ marginRight: 16, maxWidth: 140 }}>
      <Text numberOfLines={1} style={{ color: p.cyan, fontWeight: '700', fontSize: 15 }}>
        {profile ? profileName(profile) : 'Profil yok'}
      </Text>
    </Pressable>
  );
}

export default function TabsLayout() {
  const p = usePalette();
  const insets = useSafeAreaInsets();
  const { connection, loading } = useConnection();
  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={p.ink} />;
  if (!connection) return <Redirect href="/baglanti" />;
  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: p.ground, borderBottomColor: p.rule },
        headerTintColor: p.ink,
        headerTitleStyle: { fontWeight: '800' },
        headerRight: () => <ProfileButton />,
        tabBarActiveTintColor: p.cyan,
        tabBarInactiveTintColor: p.mute,
        tabBarStyle: { backgroundColor: p.ground, borderTopColor: p.rule, height: 58 + insets.bottom },
        tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
        tabBarHideOnKeyboard: true,
        sceneStyle: { backgroundColor: p.ground, backgroundImage: FILL.page },
      }}>
      <Tabs.Screen
        name="index"
        options={{ title: 'Öğün analizi', tabBarLabel: 'Öğün', tabBarIcon: icon('restaurant-outline') }}
      />
      <Tabs.Screen
        name="etiket"
        options={{ title: 'Etiket kontrolü', tabBarLabel: 'Etiket', tabBarIcon: icon('scan-outline') }}
      />
      <Tabs.Screen name="bugun" options={{ title: 'Bugün', tabBarIcon: icon('today-outline') }} />
      <Tabs.Screen name="hafta" options={{ title: 'Haftalık', tabBarIcon: icon('calendar-outline') }} />
      <Tabs.Screen name="gecmis" options={{ title: 'Geçmiş', tabBarIcon: icon('time-outline') }} />
      <Tabs.Screen name="profilim" options={{ title: 'Profil', tabBarIcon: icon('person-outline') }} />
    </Tabs>
  );
}
