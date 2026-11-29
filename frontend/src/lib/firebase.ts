import { initializeApp, getApps, type FirebaseApp } from 'firebase/app';
import { getAuth, GoogleAuthProvider, type Auth } from 'firebase/auth';
import {
  doc,
  getDoc,
  getFirestore,
  serverTimestamp,
  setDoc,
  type Firestore,
} from 'firebase/firestore';

const firebaseConfig = {
  apiKey: (import.meta.env.VITE_FIREBASE_API_KEY || '').trim(),
  authDomain: (import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || '').trim(),
  projectId: (import.meta.env.VITE_FIREBASE_PROJECT_ID || '').trim(),
  appId: (import.meta.env.VITE_FIREBASE_APP_ID || '').trim(),
  messagingSenderId: (import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '').trim(),
};

export const isFirebaseConfigured = Boolean(firebaseConfig.apiKey && firebaseConfig.projectId);

let firebaseApp: FirebaseApp | null = null;
let firebaseAuth: Auth | null = null;
let firestoreDb: Firestore | null = null;
let googleProvider: GoogleAuthProvider | null = null;

if (isFirebaseConfigured) {
  firebaseApp = getApps().length > 0 ? getApps()[0] : initializeApp(firebaseConfig);
  firebaseAuth = getAuth(firebaseApp);
  firestoreDb = getFirestore(firebaseApp);
  googleProvider = new GoogleAuthProvider();
}

export { firebaseAuth, firestoreDb, googleProvider };

export interface UserPreferences {
  defaultMarketplace?: 'marketplace_a' | 'marketplace_b';
  compactView?: boolean;
}

const syncedUids = new Set<string>();

export async function syncFirestoreUserProfile(
  uid: string,
  email: string,
  fullName: string
): Promise<void> {
  if (!firestoreDb || !uid || syncedUids.has(uid)) return;
  try {
    const ref = doc(firestoreDb, 'users', uid);
    const snap = await getDoc(ref);
    if (!snap.exists()) {
      await setDoc(ref, {
        uid,
        email,
        fullName,
        preferences: { defaultMarketplace: 'marketplace_a', compactView: false },
        createdAt: serverTimestamp(),
        updatedAt: serverTimestamp(),
      });
    } else {
      await setDoc(
        ref,
        {
          uid,
          email,
          fullName,
          updatedAt: serverTimestamp(),
        },
        { merge: true }
      );
    }
    syncedUids.add(uid);
  } catch {
    // Firestore profile sync is lightweight and non-blocking for relational workflows
  }
}

export async function getFirestoreUserPreferences(uid: string): Promise<UserPreferences | null> {
  if (!firestoreDb || !uid) return null;
  try {
    const snap = await getDoc(doc(firestoreDb, 'users', uid));
    if (!snap.exists()) return null;
    return (snap.data()?.preferences as UserPreferences) || null;
  } catch {
    return null;
  }
}
