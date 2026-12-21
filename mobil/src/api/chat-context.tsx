import * as SecureStore from 'expo-secure-store';
import { createContext, type ReactNode, use, useEffect, useState } from 'react';

import { clearChat, errorText, getStatus, sendMeal, type Status } from './client';
import { useConnection } from './connection-context';
import type { MealReply } from './types';

const SAVE_KEY = 'gecmise_kaydet';

export type ChatMessage = { id: number; role: 'user' | 'assistant'; text: string; reply?: MealReply; error?: boolean };

type ChatState = {
  status: Status | null;
  save: boolean;
  setSave: (value: boolean) => void;
  messages: (profileId: number) => ChatMessage[];
  busy: (profileId: number) => boolean;
  send: (profileId: number, text: string) => Promise<boolean>;
  clear: (profileId: number) => Promise<void>;
  changes: number;
};

const ChatContext = createContext<ChatState | null>(null);
let nextId = 1;

export function ChatProvider({ children }: { children: ReactNode }) {
  const { connection } = useConnection();
  const [status, setStatus] = useState<Status | null>(null);
  const [stored, setStored] = useState<boolean | null>(null);
  const [byProfile, setByProfile] = useState<Record<number, ChatMessage[]>>({});
  const [pending, setPending] = useState<Record<number, boolean>>({});
  const [changes, setChanges] = useState(0);

  useEffect(() => {
    SecureStore.getItemAsync(SAVE_KEY).then((value) => value !== null && setStored(value === '1'));
  }, []);

  useEffect(() => {
    if (!connection) return;
    let live = true;
    getStatus(connection).then(
      (value) => live && setStatus(value),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [connection]);

  const setSave = (value: boolean) => {
    setStored(value);
    SecureStore.setItemAsync(SAVE_KEY, value ? '1' : '0');
  };

  const add = (profileId: number, message: Omit<ChatMessage, 'id'>) =>
    setByProfile((all) => ({ ...all, [profileId]: [...(all[profileId] ?? []), { ...message, id: nextId++ }] }));

  const save = stored ?? status?.save_history ?? false;

  const send = async (profileId: number, text: string) => {
    if (!connection) return false;
    add(profileId, { role: 'user', text });
    setPending((p) => ({ ...p, [profileId]: true }));
    try {
      const reply = await sendMeal(connection, profileId, text, save);
      add(profileId, { role: 'assistant', text: reply.text, reply });
      setChanges((c) => c + 1);
      return true;
    } catch (e) {
      add(profileId, { role: 'assistant', text: errorText(e), error: true });
      return false;
    } finally {
      setPending((p) => ({ ...p, [profileId]: false }));
    }
  };

  const clear = async (profileId: number) => {
    setByProfile((all) => ({ ...all, [profileId]: [] }));
    if (connection) await clearChat(connection, profileId).catch(() => undefined);
    setChanges((c) => c + 1);
  };

  return (
    <ChatContext
      value={{
        status,
        save,
        setSave,
        messages: (id) => byProfile[id] ?? [],
        busy: (id) => !!pending[id],
        send,
        clear,
        changes,
      }}>
      {children}
    </ChatContext>
  );
}

export function useChat(): ChatState {
  const state = use(ChatContext);
  if (!state) throw new Error('ChatProvider eksik');
  return state;
}
