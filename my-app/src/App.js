import 'bootstrap/dist/css/bootstrap.min.css';
import './App.css';

import { BrowserRouter as Router, Route, Routes } from "react-router-dom";
import Login from "./components/login";
import Register from "./components/register";
import Dashboard from "./components/dashboard";
import AuthProvider from "./components/hooks/AuthProvider";
import PrivateRoute from "./components/router/route";
import AppHeader from "./components/header";
import RecSystem from "./components/RecSystem";
import AuraChat from "./components/AuraChat";
import GoogleSignup from "./components/GoogleSignup";
import { EMAIL_SIGNUP_ENABLED } from "./components/GoogleButton";

function App() {
  return (
    <div className="App">
      <Router>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={EMAIL_SIGNUP_ENABLED ? <Register /> : <GoogleSignup />} />
            <Route element={<PrivateRoute />}>
              <Route path="/dashboard" element={<Dashboard />} />
            </Route>
            <Route
              path="/chat"
              element={
                <>
                  <header id="header">
                    <AppHeader />
                  </header>
                  <main>
                    <AuraChat />
                  </main>
                </>
              }
            />
            <Route
              path="/"
              element={
                <>
                  <header id="header">
                    <AppHeader />
                  </header>
                  <main>
                    <RecSystem/>
                  </main>
                </>
              }
            />
          </Routes>
          <footer style={{ padding: '24px 16px', textAlign: 'center', fontSize: '13px', color: '#6b6b6b' }}>
            Fragrance data from the{' '}
            <a href="https://www.kaggle.com/datasets/olgagmiufana1/fragrantica-com-fragrance-dataset" target="_blank" rel="noreferrer">
              Fragrantica.com Fragrance Dataset
            </a>{' '}
            by Olga G., licensed under{' '}
            <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noreferrer">CC BY-NC-SA 4.0</a>.
          </footer>
        </AuthProvider>
      </Router>
    </div>
  );
}

export default App;
