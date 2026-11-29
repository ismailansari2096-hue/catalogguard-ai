import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import {
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
} from 'firebase/auth';
import { api, getAuthToken, setAuthToken, setTokenProvider } from '../api/client';
import {
  firebaseAuth,
  googleProvider,
  isFirebaseConfigured,
  syncFirestoreUserProfile,
} from '../lib/firebase';
import type { User } from '../types';

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<void>;
  googleLogin: (credential: string) => Promise<void>;
  firebaseGoogleLogin: () => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function mapFirebaseError(err: unknown): Error {
  const msg = err instanceof Error ? err.message : String(err);
  if (msg.includes('auth/invalid-credential') || msg.includes('auth/wrong-password') || msg.includes('auth/user-not-found')) {
    return new Error('Invalid email or password.');
  }
  if (msg.includes('auth/email-already-in-use')) {
    return new Error('An account with this email already exists.');
  }
  if (msg.includes('auth/weak-password')) {
    return new Error('Password must be at least 8 characters.');
  }
  if (msg.includes('auth/popup-closed-by-user')) {
    return new Error('Google sign-in popup was closed before completing.');
  }
  if (msg.includes('auth/network-request-failed')) {
    return new Error('Network error communicating with authentication service.');
  }
  return err instanceof Error ? err : new Error('Authentication failed.');
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(
    isFirebaseConfigured ? true : Boolean(getAuthToken())
  );
  const registeringRef = useRef(false);

  const logout = useCallback(() => {
    setAuthToken(null);
    setUser(null);
    if (isFirebaseConfigured && firebaseAuth) {
      signOut(firebaseAuth).catch(() => {});
    }
  }, []);

  useEffect(() => {
    if (isFirebaseConfigured && firebaseAuth) {
      setTokenProvider(async () => {
        const fbUser = firebaseAuth?.currentUser;
        return fbUser ? fbUser.getIdToken() : null;
      });

      const unsub = onAuthStateChanged(firebaseAuth, async (fbUser) => {
        if (registeringRef.current) {
          return;
        }
        if (!fbUser) {
          setUser(null);
          setLoading(false);
          return;
        }
        try {
          const me = await api.me();
          setUser(me);
          await syncFirestoreUserProfile(
            fbUser.uid,
            me.email,
            me.full_name || fbUser.displayName || me.email
          );
        } catch {
          setUser(null);
        } finally {
          setLoading(false);
        }
      });

      return () => {
        unsub();
        setTokenProvider(null);
      };
    }

    const token = getAuthToken();
    if (!token) {
      setLoading(false);
      return;
    }
    api
      .me()
      .then((u) => setUser(u))
      .catch(() => {
        setAuthToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const handler = () => logout();
    window.addEventListener('cg:unauthorized', handler);
    return () => window.removeEventListener('cg:unauthorized', handler);
  }, [logout]);

  const login = useCallback(async (email: string, password: string) => {
    if (isFirebaseConfigured && firebaseAuth) {
      try {
        const cred = await signInWithEmailAndPassword(firebaseAuth, email.trim(), password);
        const me = await api.me();
        setUser(me);
        await syncFirestoreUserProfile(cred.user.uid, me.email, me.full_name);
        return;
      } catch (err) {
        throw mapFirebaseError(err);
      }
    }
    const res = await api.login({ email, password });
    setAuthToken(res.access_token);
    setUser(res.user);
  }, []);

  const register = useCallback(async (email: string, password: string, fullName: string) => {
    if (isFirebaseConfigured && firebaseAuth) {
      registeringRef.current = true;
      try {
        const cred = await createUserWithEmailAndPassword(firebaseAuth, email.trim(), password);
        if (fullName.trim()) {
          await updateProfile(cred.user, { displayName: fullName.trim() });
          await cred.user.getIdToken(true);
        }
        const me = await api.me();
        setUser(me);
        await syncFirestoreUserProfile(cred.user.uid, me.email, fullName.trim() || me.full_name);
        return;
      } catch (err) {
        throw mapFirebaseError(err);
      } finally {
        registeringRef.current = false;
      }
    }
    const res = await api.register({ email, password, full_name: fullName });
    setAuthToken(res.access_token);
    setUser(res.user);
  }, []);

  const googleLogin = useCallback(async (credential: string) => {
    const res = await api.googleLogin(credential);
    setAuthToken(res.access_token);
    setUser(res.user);
  }, []);

  const firebaseGoogleLogin = useCallback(async () => {
    if (!isFirebaseConfigured || !firebaseAuth || !googleProvider) {
      throw new Error('Firebase Google Sign-In is not configured.');
    }
    try {
      const cred = await signInWithPopup(firebaseAuth, googleProvider);
      const me = await api.me();
      setUser(me);
      await syncFirestoreUserProfile(cred.user.uid, me.email, me.full_name);
    } catch (err) {
      throw mapFirebaseError(err);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{ user, loading, login, register, googleLogin, firebaseGoogleLogin, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
