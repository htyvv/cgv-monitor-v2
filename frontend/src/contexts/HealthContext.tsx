import { createContext, useContext, useEffect, useState } from "react";
import { api, HealthInfo } from "../api";

type HealthContextValue = {
  health: HealthInfo | null;
  healthErr: boolean;
  refresh: () => Promise<void>;
};

const HealthContext = createContext<HealthContextValue | null>(null);

export function HealthProvider({ children }: { children: React.ReactNode }) {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [healthErr, setHealthErr] = useState(false);

  const tick = async () => {
    try {
      const h = await api.health();
      setHealth(h);
      setHealthErr(false);
    } catch {
      setHealthErr(true);
    }
  };

  useEffect(() => {
    tick();
    const id = setInterval(tick, 5000);
    return () => clearInterval(id);
  }, []);

  return (
    <HealthContext.Provider value={{ health, healthErr, refresh: tick }}>
      {children}
    </HealthContext.Provider>
  );
}

export function useHealth() {
  const ctx = useContext(HealthContext);
  if (!ctx) {
    throw new Error("useHealth must be used within HealthProvider");
  }
  return ctx;
}
