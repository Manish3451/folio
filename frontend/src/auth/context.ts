import { createContext, useContext } from "react";

export type AuthMode = "dev" | "supabase";
export type AuthStatus = "loading" | "signed_out" | "signed_in" | "unavailable";

export interface Auth {
  status: AuthStatus;
  mode: AuthMode | null;
  email: string | null;
  /** Why auth could not start (server down, Supabase not configured). */
  problem: string | null;
  /** True after a Supabase "reset password" link was opened: the reset page may set a new password. */
  recovering: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  /** Returns true when the user must confirm their email before they can sign in. */
  signUp: (name: string, email: string, password: string) => Promise<boolean>;
  sendReset: (email: string) => Promise<void>;
  updatePassword: (password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

export const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
