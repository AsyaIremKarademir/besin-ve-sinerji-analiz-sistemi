import * as SecureStore from 'expo-secure-store';
import { createContext, type ReactNode, use, useEffect, useState } from 'react';

import { deleteProfile, errorText, getOptions, getProfiles, saveProfile } from './client';
import type { Connection } from './connection';
import { useConnection } from './connection-context';
import type { Options, Profile, ProfileInput, SavedProfile } from './types';

const SELECTED_KEY = 'secili_profil';

type Loaded = { connection: Connection; round: number; options?: Options; profiles?: Profile[]; error?: string };

type ProfileState = {
  options: Options | null;
  profiles: Profile[];
  profile: Profile | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
  select: (id: number) => void;
  save: (input: ProfileInput, id?: number) => Promise<SavedProfile>;
  remove: (id: number) => Promise<void>;
};

const ProfileContext = createContext<ProfileState | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const { connection } = useConnection();
  const [round, setRound] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  useEffect(() => {
    SecureStore.getItemAsync(SELECTED_KEY).then((value) => value && setSelectedId(Number(value)));
  }, []);

  useEffect(() => {
    if (!connection) return;
    let live = true;
    Promise.all([getOptions(connection), getProfiles(connection)]).then(
      ([options, profiles]) => live && setLoaded({ connection, round, options, profiles }),
      (e) => live && setLoaded({ connection, round, error: errorText(e) }),
    );
    return () => {
      live = false;
    };
  }, [connection, round]);

  const current = loaded && loaded.connection === connection ? loaded : null;
  const profiles = current?.profiles ?? [];
  const profile = profiles.find((p) => p.id === selectedId) ?? profiles[0] ?? null;

  const select = (id: number) => {
    setSelectedId(id);
    SecureStore.setItemAsync(SELECTED_KEY, String(id));
  };

  const save = async (input: ProfileInput, id?: number) => {
    if (!connection) throw new Error('Bağlantı yok');
    const saved = await saveProfile(connection, input, id);
    setLoaded((old) =>
      old?.profiles
        ? {
            ...old,
            profiles:
              id === undefined
                ? [...old.profiles, saved.profile]
                : old.profiles.map((p) => (p.id === id ? saved.profile : p)),
          }
        : old,
    );
    select(saved.profile.id);
    return saved;
  };

  const remove = async (id: number) => {
    if (!connection) throw new Error('Bağlantı yok');
    await deleteProfile(connection, id);
    setLoaded((old) => (old?.profiles ? { ...old, profiles: old.profiles.filter((p) => p.id !== id) } : old));
  };

  return (
    <ProfileContext
      value={{
        options: current?.options ?? null,
        profiles,
        profile,
        loading: !!connection && (!current || current.round !== round),
        error: current?.error ?? null,
        reload: () => setRound((r) => r + 1),
        select,
        save,
        remove,
      }}>
      {children}
    </ProfileContext>
  );
}

export function useProfiles(): ProfileState {
  const state = use(ProfileContext);
  if (!state) throw new Error('ProfileProvider eksik');
  return state;
}
