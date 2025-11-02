# Transaction Summary API

A FastAPI application for uploading CSV transaction files and retrieving user transaction summaries. Supports session-based data isolation and concurrent requests.

---

## Setup

1. Clone the repository

2. Create and activate a virtual environment:

```bash
# Linux / macOS
python -m venv venv
source venv/bin/activate

# Windows (PowerShell)
python -m venv venv
venv\Scripts\Activate.ps1

# Windows (cmd)
venv\Scripts\activate.bat
```

3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Run the API locally:

```bash
# from repository root (project uses src/main.py)
uvicorn src.main:app --reload --host 127.0.0.1 --port 8000
```

The API will run locally on http://127.0.0.1:8000 and the interactive docs are accessible through http://127.0.0.1:8000/docs.

---

## API Endpoints

### Upload CSV

`POST /upload` - Accepts a CSV file upload and sets session cookie

**Required Path Parameter:**

- `CSV` → must be valid format and have these headers:  
`transaction_id,user_id,product_id,timestamp,transaction_amount`

Request example (curl):

```bash
curl -c cookies.txt -X POST "http://127.0.0.1:8000/upload" \
  -F "file=@dummy_transactions_0.csv;type=text/csv"
```

Response:

```json
{
  "message": "File uploaded successfully"
}
```

The server sets a session cookie named `session_id` which must be saved to a relevant `cookies.txt` or equivalent for following `summary` requests.

### Get User Summary

`GET /summary/{user_id}` - Returns the summary statistics for a specific user in the currently active session. You can optionally specify a time frame (in days) to limit the summary to a specific date range (default is set to 30 days).

**Required Path Parameter:**

- `user_id` → the user ID to query (string or integer)  

**Optional Query Parameter:**

- `time_frame` → integer, number of days to look back from today (default: `30`)  

Request using curl:

```bash
# Using default time_frame of 30 days
curl -b cookies.txt "http://127.0.0.1:8000/summary/{user_id}"

# Specifying a custom time frame
curl -b cookies.txt "http://127.0.0.1:8000/summary/{user_id}?time_frame={days}"

```

JSON response example:

```json
{
  "summary": {
    "max_transaction": 300.0,
    "min_transaction": 100.0,
    "mean_transaction": 200.0
  }
}
```

---

## Usage from another Python program

```python
import requests

# Upload CSV
files = {'file': open('{CSV}', 'rb')}
upload_resp = requests.post("http://127.0.0.1:8000/upload", files=files)
session_cookie = upload_resp.cookies.get('session_id')

# Get summary with optional time frame parameter
summary_resp = requests.get(
    "http://127.0.0.1:8000/summary/{user_id}",
    cookies={'session_id': session_cookie},
    params={'time_frame': {time_frame}}
)
print(summary_resp.json())
```


---

## Testing

Navigate to `src` directory to run the unit tests for the API endpoints.

Run tests:

```bash
pytest -s -v
```