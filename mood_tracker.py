"""
Dear Diary (But Make It Data) — a beginner Python + Streamlit project

FEATURES:
- Password-protected private journals per user (with security-question recovery
  and an admin override for account recovery)
- Mood + notes + tags, with an optional "share just this entry" toggle
- A public Weekly Vibe Check (mood only, never notes) and a Shared Entries feed
  with reactions from other users
- Streaks (current + longest ever) and milestone badges
- Daily writing prompts, a "Quick check-in" mode, and full entry editing
- Monthly recap, "On this day" throwback, keyword-to-mood correlation
- Soft-delete trash bin (restore or permanently erase), CSV export
- Real timestamps: which day+time you're logging FOR vs. when you actually saved it

NOT YET INCLUDED (intentionally): a fully custom mood scale per user, and
multiple entries per day. Both would change how entries are identified
throughout the app (currently: one entry per user per calendar date), so
they're planned as a separate, more careful update.

HOW TO RUN THIS:
1. pip install streamlit pandas altair
2. streamlit run mood_tracker.py
"""

import streamlit as st
import pandas as pd
import altair as alt
import hashlib
from datetime import date, datetime, timedelta
import os

# ---------------------------------------------------------
# CONFIG
# ---------------------------------------------------------
DATA_FILE = "mood_data.csv"
USERS_FILE = "users.csv"
TRASH_FILE = "mood_trash.csv"
ADMIN_FILE = "admin_password.txt"
REACTIONS_FILE = "reactions.csv"

MOOD_SCALE = {
    "😞 Rough": 1,
    "😕 Not great": 2,
    "😐 Okay": 3,
    "🙂 Good": 4,
    "😄 Amazing": 5,
}
MOOD_LABELS = {v: k for k, v in MOOD_SCALE.items()}

WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

REACTION_OPTIONS = ["👍", "❤️", "🎉", "🫂"]

DAILY_PROMPTS = [
    "What's one thing you're grateful for today?",
    "What made you smile today?",
    "What's something that challenged you today?",
    "Who made your day better?",
    "What's one small win from today?",
    "What are you looking forward to?",
    "What's something you learned today?",
    "What would make tomorrow better than today?",
    "Describe today in three words.",
    "What's weighing on your mind right now?",
    "What's something you're proud of this week?",
    "What do you wish you'd done differently today?",
]

COUNT_BADGES = [
    (1, "🌱 First Entry"),
    (7, "📝 7 Entries"),
    (30, "📚 30 Entries"),
    (100, "🏆 100 Entries"),
]
STREAK_BADGES = [
    (3, "🔥 3-Day Streak"),
    (7, "🔥🔥 7-Day Streak"),
    (30, "🔥🔥🔥 30-Day Streak"),
]


def mood_category(mood_num):
    if mood_num <= 2:
        return "Rough"
    elif mood_num == 3:
        return "Okay"
    else:
        return "Good"


CATEGORY_COLORS = {"Rough": "#e74c3c", "Okay": "#f1c40f", "Good": "#2ecc71"}

# ---------------------------------------------------------
# PAGE SETUP
# ---------------------------------------------------------
st.set_page_config(page_title="Dear Diary (But Make It Data)", page_icon="📓", layout="centered")
st.title("📓 Dear Diary (But Make It Data)")
st.caption("The journal that remembers every version of you — including the Monday one.")

if "authenticated_user" not in st.session_state:
    st.session_state.authenticated_user = None
if "admin_unlocked" not in st.session_state:
    st.session_state.admin_unlocked = False

# ---------------------------------------------------------
# JOURNAL DATA HELPERS
# ---------------------------------------------------------
def load_data():
    if os.path.exists(DATA_FILE):
        df = pd.read_csv(DATA_FILE, parse_dates=["date"])
        if "user" not in df.columns:
            df["user"] = "Me"
        if "logged_at" not in df.columns:
            df["logged_at"] = pd.NaT
        else:
            df["logged_at"] = pd.to_datetime(df["logged_at"])
        if "entry_time" not in df.columns:
            df["entry_time"] = ""
        else:
            df["entry_time"] = df["entry_time"].fillna("")
        if "tags" not in df.columns:
            df["tags"] = ""
        else:
            df["tags"] = df["tags"].fillna("")
        if "shared" not in df.columns:
            df["shared"] = False
        else:
            df["shared"] = df["shared"].fillna(False).astype(bool)
        return df
    return pd.DataFrame(columns=["date", "user", "mood", "note", "logged_at", "entry_time", "tags", "shared"])


def save_entry(entry_date, entry_time, user, mood, note, tags="", shared=False):
    df = load_data()
    df = df[~((df["date"] == pd.Timestamp(entry_date)) & (df["user"] == user))]
    new_row = pd.DataFrame(
        [{
            "date": pd.Timestamp(entry_date),
            "user": user,
            "mood": mood,
            "note": note,
            "logged_at": datetime.now(),
            "entry_time": entry_time.strftime("%H:%M"),
            "tags": tags,
            "shared": shared,
        }]
    )
    df = pd.concat([df, new_row], ignore_index=True).sort_values("date")
    df.to_csv(DATA_FILE, index=False)
    return df


def load_trash():
    if os.path.exists(TRASH_FILE):
        return pd.read_csv(TRASH_FILE, parse_dates=["date", "deleted_at"])
    return pd.DataFrame(columns=["date", "user", "mood", "note", "logged_at", "entry_time", "tags", "shared", "deleted_at"])


def delete_entry(entry_date, user):
    df = load_data()
    row_to_delete = df[(df["date"] == pd.Timestamp(entry_date)) & (df["user"] == user)]
    df = df[~((df["date"] == pd.Timestamp(entry_date)) & (df["user"] == user))]
    df.to_csv(DATA_FILE, index=False)
    if not row_to_delete.empty:
        trash = load_trash()
        trashed_row = row_to_delete.copy()
        trashed_row["deleted_at"] = datetime.now()
        pd.concat([trash, trashed_row], ignore_index=True).to_csv(TRASH_FILE, index=False)


def restore_entry(entry_date, user):
    trash = load_trash()
    row_to_restore = trash[(trash["date"] == pd.Timestamp(entry_date)) & (trash["user"] == user)]
    trash = trash[~((trash["date"] == pd.Timestamp(entry_date)) & (trash["user"] == user))]
    trash.to_csv(TRASH_FILE, index=False)
    if not row_to_restore.empty:
        df = load_data()
        df = df[~((df["date"] == pd.Timestamp(entry_date)) & (df["user"] == user))]
        restored_row = row_to_restore.drop(columns=["deleted_at"])
        pd.concat([df, restored_row], ignore_index=True).sort_values("date").to_csv(DATA_FILE, index=False)


def permanently_delete_trash_entry(entry_date, user):
    trash = load_trash()
    trash = trash[~((trash["date"] == pd.Timestamp(entry_date)) & (trash["user"] == user))]
    trash.to_csv(TRASH_FILE, index=False)


def current_streak(user_dates):
    if len(user_dates) == 0:
        return 0
    unique_dates = sorted(set(user_dates), reverse=True)
    streak = 1
    for i in range(len(unique_dates) - 1):
        if (unique_dates[i] - unique_dates[i + 1]).days == 1:
            streak += 1
        else:
            break
    return streak


def longest_streak_ever(user_dates):
    if len(user_dates) == 0:
        return 0
    unique_dates = sorted(set(user_dates))
    longest = 1
    current = 1
    for i in range(1, len(unique_dates)):
        if (unique_dates[i] - unique_dates[i - 1]).days == 1:
            current += 1
            longest = max(longest, current)
        else:
            current = 1
    return longest


def earned_badges(total_entries, longest_streak):
    badges = [label for threshold, label in COUNT_BADGES if total_entries >= threshold]
    badges += [label for threshold, label in STREAK_BADGES if longest_streak >= threshold]
    return badges


def week_range(target_date):
    start = target_date - timedelta(days=target_date.weekday())
    end = start + timedelta(days=6)
    return start, end


def get_daily_prompt():
    day_index = date.today().timetuple().tm_yday
    return DAILY_PROMPTS[day_index % len(DAILY_PROMPTS)]


def on_this_day_entries(df_user, today):
    if df_user.empty:
        return df_user
    matches = df_user[
        (df_user["date"].dt.month == today.month)
        & (df_user["date"].dt.day == today.day)
        & (df_user["date"].dt.date != today)
    ]
    return matches.sort_values("date", ascending=False)


def monthly_recap(df_user, year, month):
    month_data = df_user[(df_user["date"].dt.year == year) & (df_user["date"].dt.month == month)]
    if month_data.empty:
        return None
    best_row = month_data.loc[month_data["mood"].idxmax()]
    worst_row = month_data.loc[month_data["mood"].idxmin()]
    return {
        "avg_mood": round(month_data["mood"].mean(), 1),
        "entry_count": len(month_data),
        "best_date": best_row["date"].date(),
        "best_mood": int(best_row["mood"]),
        "worst_date": worst_row["date"].date(),
        "worst_mood": int(worst_row["mood"]),
        "longest_streak": longest_streak_ever(month_data["date"].dt.date.tolist()),
    }


def keyword_mood_correlation(df_user, keyword):
    notes = df_user["note"].fillna("")
    has_keyword = notes.str.contains(keyword, case=False, regex=False)
    with_kw = df_user[has_keyword]
    without_kw = df_user[~has_keyword]
    return {
        "with_avg": round(with_kw["mood"].mean(), 1) if not with_kw.empty else None,
        "with_count": len(with_kw),
        "without_avg": round(without_kw["mood"].mean(), 1) if not without_kw.empty else None,
        "without_count": len(without_kw),
    }


def load_reactions():
    if os.path.exists(REACTIONS_FILE):
        return pd.read_csv(REACTIONS_FILE, parse_dates=["entry_date"])
    return pd.DataFrame(columns=["entry_date", "entry_user", "reactor", "reaction", "timestamp"])


def add_reaction(entry_date, entry_user, reactor, reaction):
    reactions = load_reactions()
    new_row = pd.DataFrame(
        [{"entry_date": pd.Timestamp(entry_date), "entry_user": entry_user, "reactor": reactor,
          "reaction": reaction, "timestamp": datetime.now()}]
    )
    pd.concat([reactions, new_row], ignore_index=True).to_csv(REACTIONS_FILE, index=False)


def get_reaction_counts(entry_date, entry_user):
    reactions = load_reactions()
    if reactions.empty:
        return {}
    match = reactions[(reactions["entry_date"] == pd.Timestamp(entry_date)) & (reactions["entry_user"] == entry_user)]
    return match["reaction"].value_counts().to_dict()


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def load_users():
    if os.path.exists(USERS_FILE):
        users = pd.read_csv(USERS_FILE)
        if "recovery_hash" not in users.columns:
            users["recovery_hash"] = ""
        return users
    return pd.DataFrame(columns=["user", "password_hash", "recovery_hash"])


def register_user(user, password, recovery_answer):
    users = load_users()
    users = users[users["user"] != user]
    new_row = pd.DataFrame(
        [{"user": user, "password_hash": hash_password(password),
          "recovery_hash": hash_password(recovery_answer.strip().lower())}]
    )
    pd.concat([users, new_row], ignore_index=True).to_csv(USERS_FILE, index=False)


def check_password(user, password):
    users = load_users()
    match = users[users["user"] == user]
    if match.empty:
        return False
    return match.iloc[0]["password_hash"] == hash_password(password)


def check_recovery_answer(user, answer):
    users = load_users()
    match = users[users["user"] == user]
    if match.empty or match.iloc[0]["recovery_hash"] == "":
        return False
    return match.iloc[0]["recovery_hash"] == hash_password(answer.strip().lower())


def reset_password(user, new_password):
    users = load_users()
    users.loc[users["user"] == user, "password_hash"] = hash_password(new_password)
    users.to_csv(USERS_FILE, index=False)


def delete_user(user):
    users = load_users()
    users = users[users["user"] != user]
    users.to_csv(USERS_FILE, index=False)
    journal = load_data()
    journal = journal[journal["user"] != user]
    journal.to_csv(DATA_FILE, index=False)


def delete_user_login_only(user):
    users = load_users()
    users = users[users["user"] != user]
    users.to_csv(USERS_FILE, index=False)


def admin_password_is_set():
    return os.path.exists(ADMIN_FILE)


def set_admin_password(password):
    with open(ADMIN_FILE, "w") as f:
        f.write(hash_password(password))


def check_admin_password(password):
    if not admin_password_is_set():
        return False
    with open(ADMIN_FILE, "r") as f:
        stored_hash = f.read().strip()
    return stored_hash == hash_password(password)


# ===========================================================
# SECTION 1: WEEKLY VIBE CHECK — visible to everyone, mood only
# ===========================================================
st.header("📊 Weekly Vibe Check (everyone's mood — notes stay private)")

df_all = load_data()

week_choice = st.radio(
    "Which week?", ["This week (so far)", "Last week (complete)"], horizontal=True, key="week_choice"
)
ref_date = date.today() if week_choice == "This week (so far)" else date.today() - timedelta(days=7)
start, end = week_range(ref_date)
st.caption(f"Showing **{start.strftime('%b %d')} – {end.strftime('%b %d')}**")

week_data = df_all[
    (df_all["date"] >= pd.Timestamp(start)) & (df_all["date"] <= pd.Timestamp(end))
][["date", "user", "mood"]]

if week_data.empty:
    st.info("No entries logged for this week yet.")
else:
    chart_data = week_data.copy()
    chart_data["weekday"] = chart_data["date"].dt.day_name()

    line_chart = (
        alt.Chart(chart_data)
        .mark_line(point=True)
        .encode(
            x=alt.X("weekday:N", sort=WEEKDAY_ORDER, title="Day"),
            y=alt.Y("mood:Q", title="Mood (1-5)", scale=alt.Scale(domain=[1, 5])),
            color=alt.Color("user:N", title="User"),
            tooltip=["user:N", "weekday:N", "mood:Q"],
        )
    )
    st.altair_chart(line_chart, use_container_width=True)

    pivot = (
        week_data.assign(weekday=week_data["date"].dt.day_name())
        .pivot_table(index="user", columns="weekday", values="mood", aggfunc="mean")
        .reindex(columns=WEEKDAY_ORDER)
    )

    def to_number(value):
        if pd.isna(value):
            return "—"
        return int(value) if value == int(value) else round(value, 1)

    st.dataframe(pivot.apply(lambda col: col.map(to_number)), use_container_width=True)

st.divider()

# ===========================================================
# SECTION 2: SHARED ENTRIES — opt-in, public, with reactions
# ===========================================================
st.header("🌍 Shared Entries")
st.caption("Entries the journaler chose to share. React below — logging in required to react.")

shared_df = df_all[df_all["shared"] == True].sort_values("date", ascending=False).head(20)

if shared_df.empty:
    st.caption("No one's shared an entry yet.")
else:
    for _, row in shared_df.iterrows():
        entry_date_str = row["date"].date()
        mood_display = MOOD_LABELS.get(int(row["mood"]), "—")
        st.markdown(f"**{row['user']}** — {entry_date_str} — {mood_display}")
        if pd.notna(row["note"]) and row["note"]:
            st.write(row["note"])

        counts = get_reaction_counts(entry_date_str, row["user"])
        count_text = "  ".join(f"{emoji} {counts.get(emoji, 0)}" for emoji in REACTION_OPTIONS if counts.get(emoji, 0) > 0)
        if count_text:
            st.caption(count_text)

        if st.session_state.authenticated_user:
            react_cols = st.columns(len(REACTION_OPTIONS))
            for i, emoji in enumerate(REACTION_OPTIONS):
                if react_cols[i].button(emoji, key=f"react_{entry_date_str}_{row['user']}_{emoji}"):
                    add_reaction(entry_date_str, row["user"], st.session_state.authenticated_user, emoji)
                    st.rerun()
        else:
            st.caption("_Log in to react._")
        st.divider()

# ===========================================================
# SECTION 3: PRIVATE JOURNAL — password protected
# ===========================================================
st.sidebar.header("🔒 Your private journal")

if st.session_state.authenticated_user:
    st.sidebar.success(f"Logged in as **{st.session_state.authenticated_user}**")
    if st.sidebar.button("Log out"):
        st.session_state.authenticated_user = None
        st.rerun()

    with st.sidebar.expander("⚠️ Delete my account"):
        st.caption("This permanently deletes your login AND every journal entry you've saved. This can't be undone.")
        confirm_password = st.text_input("Re-enter your password to confirm", type="password", key="delete_confirm_pw")
        if st.button("Permanently delete my account", type="primary"):
            if check_password(st.session_state.authenticated_user, confirm_password):
                delete_user(st.session_state.authenticated_user)
                st.session_state.authenticated_user = None
                st.success("Account and all entries deleted.")
                st.rerun()
            else:
                st.error("Incorrect password — account was not deleted.")
else:
    known_users = sorted(load_users()["user"].tolist())
    name_choice = st.sidebar.selectbox("Your name", known_users + ["➕ New person..."])
    typed_name = st.sidebar.text_input("Type your name") if name_choice == "➕ New person..." else name_choice
    password_input = st.sidebar.text_input("Password", type="password")

    is_new_user = typed_name not in known_users
    recovery_answer_input = ""
    if is_new_user and typed_name:
        st.sidebar.caption("New name — this will create your account.")
        recovery_answer_input = st.sidebar.text_input(
            "Security question: what's your favorite mood-boosting snack? (used if you forget your password)"
        )

    if st.sidebar.button("Log in / Create account"):
        if not typed_name or not password_input:
            st.sidebar.error("Enter a name and password.")
        elif is_new_user:
            if not recovery_answer_input:
                st.sidebar.error("Please answer the security question too.")
            else:
                register_user(typed_name, password_input, recovery_answer_input)
                st.session_state.authenticated_user = typed_name
                st.rerun()
        elif check_password(typed_name, password_input):
            st.session_state.authenticated_user = typed_name
            st.rerun()
        else:
            st.sidebar.error("Incorrect password.")

    with st.sidebar.expander("Forgot password?"):
        forgot_users = sorted(load_users()["user"].tolist())
        if not forgot_users:
            st.caption("No accounts exist yet.")
        else:
            forgot_name = st.selectbox("Your name", forgot_users, key="forgot_name")
            forgot_answer = st.text_input("What's your favorite mood-boosting snack?", key="forgot_answer")
            new_password = st.text_input("New password", type="password", key="forgot_new_pw")
            if st.button("Reset password"):
                if check_recovery_answer(forgot_name, forgot_answer):
                    if not new_password:
                        st.error("Enter a new password.")
                    else:
                        reset_password(forgot_name, new_password)
                        st.success("Password reset! Log in with your new password above.")
                else:
                    st.error("That answer doesn't match what's on file for this account.")

current_user = st.session_state.authenticated_user

st.sidebar.divider()
with st.sidebar.expander("🛠️ Admin tools"):
    if not admin_password_is_set():
        st.caption("No admin password set up yet. Set one now so you can recover accounts later.")
        new_admin_pw = st.text_input("Create admin password", type="password", key="new_admin_pw")
        confirm_admin_pw = st.text_input("Confirm admin password", type="password", key="confirm_admin_pw")
        if st.button("Set admin password"):
            if not new_admin_pw:
                st.error("Enter a password.")
            elif new_admin_pw != confirm_admin_pw:
                st.error("Passwords don't match.")
            else:
                set_admin_password(new_admin_pw)
                st.success("Admin password set. Re-open this panel to use it.")
    elif not st.session_state.admin_unlocked:
        admin_pw_input = st.text_input("Admin password", type="password", key="admin_pw_input")
        if st.button("Unlock admin tools"):
            if check_admin_password(admin_pw_input):
                st.session_state.admin_unlocked = True
                st.rerun()
            else:
                st.error("Incorrect admin password.")
    else:
        st.success("Admin tools unlocked.")
        if st.button("Lock admin tools"):
            st.session_state.admin_unlocked = False
            st.rerun()
        all_users = sorted(load_users()["user"].tolist())
        if not all_users:
            st.caption("No accounts exist.")
        else:
            admin_target_user = st.selectbox("Account to manage", all_users, key="admin_target_user")
            also_delete_entries = st.checkbox(
                f"Also permanently delete {admin_target_user}'s journal entries", value=False, key="also_delete_entries"
            )
            if also_delete_entries:
                st.caption(f"⚠️ This removes {admin_target_user}'s login AND all their journal entries.")
            else:
                st.caption(f"This removes only {admin_target_user}'s login. Journal entries are kept.")
            if st.button(f"Delete {admin_target_user} (admin override)", type="primary"):
                if also_delete_entries:
                    delete_user(admin_target_user)
                    st.success(f"Deleted {admin_target_user}'s account and journal entries.")
                else:
                    delete_user_login_only(admin_target_user)
                    st.success(f"Deleted {admin_target_user}'s login only. Journal entries were kept.")
                if st.session_state.authenticated_user == admin_target_user:
                    st.session_state.authenticated_user = None
                st.rerun()

if not current_user:
    st.info("🔒 Log in from the sidebar to view or add your private journal entries.")
    st.stop()

df_user = df_all[df_all["user"] == current_user]

# ---------------------------------------------------------
# HAVEN'T LOGGED TODAY NUDGE
# ---------------------------------------------------------
today_logged = not df_user[df_user["date"].dt.date == date.today()].empty
if not today_logged:
    st.warning("👋 You haven't logged today yet — even a quick check-in keeps your streak alive.")

# ---------------------------------------------------------
# TODAY'S ENTRY (Quick check-in, Full entry, or Edit existing)
# ---------------------------------------------------------
st.header("Today's entry")

mode = st.radio("Mode", ["⚡ Quick check-in", "📝 Full entry"], horizontal=True)

if mode == "⚡ Quick check-in":
    st.caption("Just tap how you're feeling — logs it for right now, no note needed.")
    quick_cols = st.columns(len(MOOD_SCALE))
    for i, (label, value) in enumerate(MOOD_SCALE.items()):
        if quick_cols[i].button(label, key=f"quick_{value}"):
            save_entry(date.today(), datetime.now().time(), current_user, value, "", tags="", shared=False)
            st.success(f"Quick-logged {label} for today.")
            st.rerun()

else:
    existing_dates = sorted(df_user["date"].dt.date.unique(), reverse=True) if not df_user.empty else []
    edit_choice = st.selectbox("New entry, or edit an existing one?", ["📝 New entry"] + [str(d) for d in existing_dates])

    if edit_choice != "📝 New entry":
        existing = df_user[df_user["date"].dt.date == pd.to_datetime(edit_choice).date()].iloc[0]
        default_date = existing["date"].date()
        default_time = datetime.strptime(existing["entry_time"], "%H:%M").time() if existing["entry_time"] else datetime.now().time()
        default_mood_label = MOOD_LABELS[int(existing["mood"])]
        default_note = existing["note"] if pd.notna(existing["note"]) else ""
        default_tags = existing["tags"] if pd.notna(existing["tags"]) else ""
        default_shared = bool(existing["shared"])
        st.info(f"Editing your entry for {default_date}. Saving will overwrite it.")
    else:
        default_date, default_time = date.today(), datetime.now().time()
        default_mood_label, default_note, default_tags, default_shared = "😐 Okay", "", "", False

    widget_key_suffix = edit_choice

    col1, col2 = st.columns([1, 2])
    with col1:
        entry_date = st.date_input("Date", value=default_date, key=f"date_{widget_key_suffix}")
        entry_time = st.time_input("Time", value=default_time, key=f"time_{widget_key_suffix}")
    with col2:
        mood_label = st.select_slider(
            "Mood", options=list(MOOD_SCALE.keys()), value=default_mood_label, key=f"mood_{widget_key_suffix}"
        )
        mood = MOOD_SCALE[mood_label]

    st.caption(f"💭 Today's prompt: _{get_daily_prompt()}_")
    note = st.text_area("Dear diary...  (private — only you can see this)", value=default_note, key=f"note_{widget_key_suffix}")
    tags_input = st.text_input("Tags (comma-separated, optional)", value=default_tags, key=f"tags_{widget_key_suffix}")
    shared_input = st.checkbox("Share this entry's mood + note publicly", value=default_shared, key=f"shared_{widget_key_suffix}")

    if st.button("Save entry"):
        save_entry(entry_date, entry_time, current_user, mood, note, tags=tags_input.strip(), shared=shared_input)
        st.success(f"Saved! {mood_label} logged for {entry_date} at {entry_time.strftime('%I:%M %p')}.")
        st.rerun()

# ---------------------------------------------------------
# STREAKS & BADGES
# ---------------------------------------------------------
if not df_user.empty:
    all_dates = df_user["date"].dt.date.tolist()
    streak = current_streak(all_dates)
    best_streak = longest_streak_ever(all_dates)

    if streak >= 2:
        st.info(f"🔥 Current streak: {streak} days in a row.")
    st.caption(f"🏅 Longest streak ever: {best_streak} days")

    badges = earned_badges(len(df_user), best_streak)
    if badges:
        st.write("**Badges earned:** " + "  ".join(badges))

# ---------------------------------------------------------
# ON THIS DAY
# ---------------------------------------------------------
throwback = on_this_day_entries(df_user, date.today())
if not throwback.empty:
    st.header("🕰️ On this day...")
    for _, row in throwback.iterrows():
        years_ago = date.today().year - row["date"].year
        mood_display = MOOD_LABELS.get(int(row["mood"]), "—")
        st.write(f"**{years_ago} year(s) ago** ({row['date'].date()}) — {mood_display}")
        if pd.notna(row["note"]) and row["note"]:
            st.caption(row["note"])

# ---------------------------------------------------------
# MONTHLY RECAP
# ---------------------------------------------------------
st.header("📅 Monthly Recap")
recap_month_choice = st.radio("Which month?", ["This month (so far)", "Last month"], horizontal=True, key="recap_month")
if recap_month_choice == "This month (so far)":
    recap_year, recap_month = date.today().year, date.today().month
else:
    first_of_this_month = date.today().replace(day=1)
    last_month_date = first_of_this_month - timedelta(days=1)
    recap_year, recap_month = last_month_date.year, last_month_date.month

recap = monthly_recap(df_user, recap_year, recap_month)
if recap is None:
    st.caption("No entries for that month yet.")
else:
    c1, c2, c3 = st.columns(3)
    c1.metric("Entries logged", recap["entry_count"])
    c2.metric("Average mood", f"{recap['avg_mood']} / 5")
    c3.metric("Longest streak", f"{recap['longest_streak']} days")
    st.write(f"🌟 Best day: **{recap['best_date']}** ({MOOD_LABELS[recap['best_mood']]})")
    st.write(f"😔 Toughest day: **{recap['worst_date']}** ({MOOD_LABELS[recap['worst_mood']]})")

# ---------------------------------------------------------
# KEYWORD-TO-MOOD CORRELATION
# ---------------------------------------------------------
st.header("🔎 Keyword-to-Mood Correlation")
keyword = st.text_input("See how a word shows up in your mood (e.g. 'tired', 'work')", key="correlation_keyword")
if keyword:
    result = keyword_mood_correlation(df_user, keyword)
    col_a, col_b = st.columns(2)
    with col_a:
        st.metric(
            f"Days mentioning '{keyword}'",
            f"{result['with_avg']} / 5" if result["with_avg"] is not None else "—",
            help=f"{result['with_count']} entries",
        )
    with col_b:
        st.metric(
            f"Days NOT mentioning it",
            f"{result['without_avg']} / 5" if result["without_avg"] is not None else "—",
            help=f"{result['without_count']} entries",
        )

# ---------------------------------------------------------
# DELETE AN ENTRY
# ---------------------------------------------------------
st.header("Delete an entry")
if df_user.empty:
    st.caption("No entries to delete yet.")
else:
    available_dates = sorted(df_user["date"].dt.date.unique(), reverse=True)
    date_to_delete = st.selectbox("Choose a date to delete", available_dates, key="date_to_delete")
    if st.button("Delete this entry", type="primary"):
        delete_entry(date_to_delete, current_user)
        st.success(f"Moved your entry for {date_to_delete} to Recently Deleted — you can restore it below.")
        st.rerun()

# ---------------------------------------------------------
# RECENTLY DELETED (restorable)
# ---------------------------------------------------------
trash_df = load_trash()
trash_user = trash_df[trash_df["user"] == current_user] if not trash_df.empty else trash_df

if not trash_user.empty:
    st.header("🗑️ Recently deleted")
    st.caption("Deleted entries land here instead of disappearing. Restore them, or erase them for good.")
    for _, row in trash_user.sort_values("deleted_at", ascending=False).iterrows():
        entry_date_str = row["date"].date()
        mood_display = MOOD_LABELS.get(int(row["mood"]), "—")
        note_preview = (row["note"][:60] + "…") if isinstance(row["note"], str) and len(row["note"]) > 60 else row["note"]
        col_a, col_b, col_c = st.columns([3, 1, 1])
        with col_a:
            st.write(f"**{entry_date_str}** — {mood_display} — _{note_preview if pd.notna(note_preview) else ''}_")
        with col_b:
            if st.button("Restore", key=f"restore_{entry_date_str}"):
                restore_entry(entry_date_str, current_user)
                st.success(f"Restored your entry for {entry_date_str}.")
                st.rerun()
        with col_c:
            if st.button("Erase for good", key=f"erase_{entry_date_str}"):
                permanently_delete_trash_entry(entry_date_str, current_user)
                st.success(f"Permanently erased the entry for {entry_date_str}.")
                st.rerun()

# ---------------------------------------------------------
# HISTORY, FILTERS, CHARTS
# ---------------------------------------------------------
st.header("Your private history")

if df_user.empty:
    st.info("No entries yet — log your first one above.")
else:
    range_choice = st.radio("Show:", ["Last 7 days", "Last 30 days", "All time"], horizontal=True, index=2, key="range_choice")
    if range_choice == "Last 7 days":
        cutoff = pd.Timestamp(date.today()) - pd.Timedelta(days=7)
        df_filtered = df_user[df_user["date"] >= cutoff]
    elif range_choice == "Last 30 days":
        cutoff = pd.Timestamp(date.today()) - pd.Timedelta(days=30)
        df_filtered = df_user[df_user["date"] >= cutoff]
    else:
        df_filtered = df_user

    if df_filtered.empty:
        st.info(f"No entries in the selected range ({range_choice.lower()}).")
    else:
        df_filtered = df_filtered.sort_values("date").copy()
        df_filtered["category"] = df_filtered["mood"].apply(mood_category)

        st.subheader("Mood chart")
        line = alt.Chart(df_filtered).mark_line(color="#cccccc").encode(x="date:T", y="mood:Q")
        points = (
            alt.Chart(df_filtered)
            .mark_circle(size=90)
            .encode(
                x="date:T", y="mood:Q",
                color=alt.Color("category:N", scale=alt.Scale(domain=list(CATEGORY_COLORS.keys()), range=list(CATEGORY_COLORS.values())), legend=alt.Legend(title="Mood")),
                tooltip=["date:T", "category:N", "note:N"],
            )
        )
        st.altair_chart(line + points, use_container_width=True)

        avg_mood = round(df_filtered["mood"].mean(), 1)
        closest = min(MOOD_LABELS.keys(), key=lambda n: abs(n - avg_mood))
        st.metric(f"Average mood ({range_choice.lower()})", f"{avg_mood} / 5  {MOOD_LABELS[closest]}")

        st.subheader("Day-of-week pattern")
        df_filtered["weekday"] = df_filtered["date"].dt.day_name()
        weekday_avg = df_filtered.groupby("weekday")["mood"].mean().reindex(WEEKDAY_ORDER).dropna()
        st.bar_chart(weekday_avg)

        st.subheader("Search & filter")
        search_term = st.text_input("Find entries containing...", placeholder="e.g. tired", key="search_term")
        all_tags = sorted(set(t.strip() for tags in df_filtered["tags"] if tags for t in tags.split(",") if t.strip()))
        tag_filter = st.selectbox("Filter by tag", ["All tags"] + all_tags, key="tag_filter")

        table_df = df_filtered
        if search_term:
            table_df = table_df[table_df["note"].fillna("").str.contains(search_term, case=False)]
        if tag_filter != "All tags":
            table_df = table_df[table_df["tags"].fillna("").str.contains(tag_filter, case=False)]
        st.caption(f"Showing {len(table_df)} entr{'y' if len(table_df) == 1 else 'ies'}.")

        st.subheader("Full history")
        display_df = table_df.sort_values("date", ascending=False).copy()
        display_df["mood"] = display_df["mood"].map(MOOD_LABELS)
        display_df["logged_at"] = display_df["logged_at"].dt.strftime("%b %d, %I:%M %p").fillna("—")
        display_df["entry_time"] = display_df["entry_time"].apply(
            lambda t: datetime.strptime(t, "%H:%M").strftime("%I:%M %p") if t else "—"
        )
        display_df["shared"] = display_df["shared"].map({True: "🌍 shared", False: ""})
        st.dataframe(
            display_df[["date", "entry_time", "mood", "note", "tags", "shared", "logged_at"]].rename(
                columns={"entry_time": "time", "logged_at": "entry saved at"}
            ),
            use_container_width=True,
            hide_index=True,
        )

        st.download_button(
            "⬇️ Download my data as CSV",
            data=df_user.to_csv(index=False).encode("utf-8"),
            file_name=f"{current_user}_mood_data.csv",
            mime="text/csv",
        )