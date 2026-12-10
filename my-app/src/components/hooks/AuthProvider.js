import { useContext, createContext, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { supabase } from "../../lib/supabase";

const AuthContext = createContext();

// Same interface the components already use (user, token, loginAction, registerAction, logOut),
// now backed by Supabase Auth. Supabase persists and refreshes the session itself.
const AuthProvider = ({ children }) => {
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setLoading(false);
    });
    const { data: sub } = supabase.auth.onAuthStateChange((_event, newSession) => setSession(newSession));
    return () => sub.subscription.unsubscribe();
  }, []);

  const loginAction = async ({ email, password }) => {
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    if (error) {
      alert(error.message);
      return;
    }
    navigate("/");
  };

  const registerAction = async ({ email, password }) => {
    const { data, error } = await supabase.auth.signUp({ email, password });
    if (error) {
      alert(error.message);
      return;
    }
    if (data.session) {
      navigate("/");
    } else {
      alert("Account created! Check your email to confirm it, then log in.");
      navigate("/login");
    }
  };

  // Google OAuth: Supabase redirects to Google and back to `returnTo` on this site,
  // where supabase-js picks the session up from the URL automatically.
  const googleLogin = async (returnTo = "/") => {
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}${returnTo}` },
    });
    if (error) alert(error.message);
  };

  const logOut = async () => {
    await supabase.auth.signOut();
    navigate("/login");
  };

  return (
    <AuthContext.Provider
      value={{
        user: session?.user ?? null,
        token: session?.access_token ?? "",
        loading,
        loginAction,
        registerAction,
        googleLogin,
        logOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export default AuthProvider;

export const useAuth = () => {
  return useContext(AuthContext);
};
