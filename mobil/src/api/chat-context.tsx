import { createContext, type ReactNode, use, useState } from 'react';

import { clearChat, errorText, sendMeal } from './client';
import type { MealReply } from './types';

export type ChatMessage = { id: number; role: 'user' | 'assistant'; text: string; reply?: MealReply; error?: boolean };

type ChatState = {
  messages: (profileId: number) => ChatMessage[];
  busy: (profileId: number) => boolean;
  send: (profileId: number, text: string) => Promise<boolean>;
  clear: (profileId: number) => Promise<void>;
  changes: number;
};

const ChatContext = createContext<ChatState | null>(null);
let nextId = 1;

export function ChatProvider({ children }: { children: ReactNode }) {
  const [byProfile, setByProfile] = useState<Record<number, ChatMessage[]>>({});
  const [pending, setPending] = useState<Record<number, boolean>>({});
  const [changes, setChanges] = useState(0);

  const add = (profileId: number, message: Omit<ChatMessage, 'id'>) =>
    setByProfile((all) => ({ ...all, [profileId]: [...(all[profileId] ?? []), { ...message, id: nextId++ }] }));

  const send = async (profileId: number, text: string) => {
    add(profileId, { role: 'user', text });
    setPending((p) => ({ ...p, [profileId]: true }));
    try {
      const reply = await sendMeal(profileId, text);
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
    await clearChat(profileId);
    setByProfile((all) => ({ ...all, [profileId]: [] }));
    setChanges((c) => c + 1);
  };

  return (
    <ChatContext
      value={{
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
