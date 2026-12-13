# Sample runs

Each folder holds one real run: `brief.json`, `brief.md`, and `transcript.json` (the request, plus
any questions the agent asked and the answers given).

| Folder | Request | What it shows |
|---|---|---|
| `01_clear_data_analyst_bangalore/` | Data Analyst, Bangalore | Clear request that goes straight through (no pause) |
| `02_ambiguous_engineer_texas/` | Engineer, Texas | Ambiguous request that triggers the clarifying pause |

Regenerate them with your own keys:

```bash
python -m scout "Data Analyst" "Bangalore" --save samples/01_clear_data_analyst_bangalore
python -m scout "Engineer" "Texas" --save samples/02_ambiguous_engineer_texas
```

Results change day to day because the postings are live. With the default JSearch provider, each run uses about 6-15 of the free 200 monthly requests.
