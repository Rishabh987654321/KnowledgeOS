-- Run once in the Supabase dashboard: SQL Editor, New query, paste, Run. Safe to run again.
--
-- Lets a signed-in person delete their own login, and nobody else's. Without it the app would need
-- Supabase's secret key, which can read and delete every account.
create or replace function public.delete_my_account() returns void
language sql security definer set search_path = '' as $$
  delete from auth.users where id = (select auth.uid());
$$;

revoke all on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;
