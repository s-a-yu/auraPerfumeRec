import { createClient } from "@supabase/supabase-js";

// Both values are public: the publishable key only grants what row-level security allows.
const url = process.env.REACT_APP_SUPABASE_URL;
const key = process.env.REACT_APP_SUPABASE_PUBLISHABLE_KEY;

if (!url || !key) {
  console.error("Missing REACT_APP_SUPABASE_URL or REACT_APP_SUPABASE_PUBLISHABLE_KEY (see my-app/.env.example)");
}

export const supabase = createClient(url, key);
