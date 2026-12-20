/* Supabase project for account sync. The publishable key is meant to be public:
   row-level security (supabase/schema.sql) keeps each account to its own rows.
   Until these are filled in, the site works fully but keeps progress on the device only. */
window.SYNC={url:'YOUR_SUPABASE_URL',key:'YOUR_PUBLISHABLE_KEY'};
