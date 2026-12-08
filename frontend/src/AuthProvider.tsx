import { useEffect, useState, type ReactNode } from "react";
import { api, getToken, clearToken } from "./api";
import { AuthContext } from "./auth-context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Awaited<ReturnType<typeof api.me>> | null>(
    null,
  );

  const [loading, setLoading] = useState(() => Boolean(getToken()));

  useEffect(() => {
    let active = true;

    const handleLogout = () => {
      if (active) {
        setUser(null);
        setLoading(false);
      }
    };

    window.addEventListener("auth:logout", handleLogout);

    if (getToken()) {
      api.me()
        .then((currentUser) => {
          if (active) setUser(currentUser);
        })
        .catch(() => {
          clearToken();
          if (active) setUser(null);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }

    return () => {
      active = false;
      window.removeEventListener("auth:logout", handleLogout);
    };
  }, []);

  async function login(email: string, password: string) {
    await api.login(email, password);
    const currentUser = await api.me();
    setUser(currentUser);
  }

  function logout() {
    clearToken();
    setUser(null);
  }

  const isStaff = user?.role === "agent" || user?.role === "admin";

  return (
    <AuthContext.Provider
      value={{ user, loading, isStaff, login, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}
