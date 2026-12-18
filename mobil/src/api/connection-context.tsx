import { createContext, type ReactNode, use, useEffect, useState } from 'react';

import { type Connection, forgetConnection, loadConnection, saveConnection } from './connection';

type ConnectionState = {
  connection: Connection | null;
  loading: boolean;
  connect: (connection: Connection) => Promise<void>;
  disconnect: () => Promise<void>;
};

const ConnectionContext = createContext<ConnectionState | null>(null);

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const [connection, setConnection] = useState<Connection | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadConnection()
      .then(setConnection)
      .finally(() => setLoading(false));
  }, []);

  const connect = async (value: Connection) => {
    await saveConnection(value);
    setConnection(value);
  };

  const disconnect = async () => {
    await forgetConnection();
    setConnection(null);
  };

  return <ConnectionContext value={{ connection, loading, connect, disconnect }}>{children}</ConnectionContext>;
}

export function useConnection(): ConnectionState {
  const state = use(ConnectionContext);
  if (!state) throw new Error('ConnectionProvider eksik');
  return state;
}
