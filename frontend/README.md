# Frontend - Smart Calendar AI

Plain HTML + CSS + JavaScript. No build step, no installation.

```
frontend/
├── index.html          the page (login + app are drawn into it by app.js)
├── css/styles.css      all styles; colours are CSS variables (--rc accent, --nv sidebar) used by the theme picker
└── js/
    ├── app.js          the whole app: login, 3 dashboards, calendar, planner, AI agent, notes, diary ...
    └── api-client.js   starter code to talk to the FastAPI backend / Supabase (not used by app.js yet)
```

## Run it
Double-click `index.html` (Chrome or Edge). On the login page choose **Student / Teacher / General** under
"or try a ready demo". The fonts load from Google Fonts; without internet the browser uses its default fonts.

For a local web server instead: `python -m http.server 5500` in this folder, then open <http://localhost:5500>.

## What is inside
* **3 separate dashboards** - Student (calendar, tasks, attendance, subjects with notes, certificates, diary, planner),
  Teacher (calendar, tasks, assigned classes, absent-roll-number tracking and report, notes, diary, planner),
  General (calendar, tasks, bills with bill copies, diary, planner).
* **Calendar** - month, week, day, year, agenda and missed events; conflict warnings; Indian holidays for any year.
* **Purva Niyojan** - plans a goal into free time (days, sessions per day, session length, time window), lets you edit,
  reject for another plan, then save.
* **AI agent** (rule-based in this version) - adds/moves/deletes events, tasks, free slots, plans, finds your files.
* **Notifications bell**, per-mode **themes** (each mode has its own colours, also on its login page), footer navigation.

## Where the data is kept
In this version everything is stored in the browser (localStorage, files in IndexedDB), separately per mode.
To use the real database, connect the app to the backend with `js/api-client.js` - see the main `README.md`.
