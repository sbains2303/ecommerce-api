from fastapi.testclient import TestClient
import main
from datetime import datetime, timedelta
import random
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import StringIO
import os

# TestClient instance for standard tests
client = TestClient(main.app)
TRANSACTIONS_FILE_PATH="sample_transactions"

def get_session_cookie(response):
    """
    Extracts the session cookie from an upload response.
    Raises ValueError if the cookie is not found since tests depend on it.
    """
    cookie_name = main.SESSION_COOKIE
    if not response.cookies.get(cookie_name):
        raise ValueError("Session cookie not found in response")
    return response.cookies.get(cookie_name)
    
def generate_timestamps(n=3, days_ago=30):
    """
    Generate n timestamps within the last 'days_ago' days.
    Used to create realistic CSV test data for the /summary endpoint.
    """
    now = datetime.now()
    return [
        (now - timedelta(days=random.randrange(days_ago))).strftime("%Y-%m-%d %H:%M:%S")
        for _ in range(n)
    ]

def generate_csv(num_rows=3, user_id="123", product_start=1, min_amount=50, max_amount=500):
    """
    Builds a CSV string to guarantee timestamps fall within last 30 days.
    """
    timestamps = generate_timestamps(num_rows)
    csv_buffer = StringIO()
    csv_buffer.write("transaction_id,user_id,product_id,timestamp,transaction_amount\n")
    
    for i in range(num_rows):
        csv_buffer.write(f"{uuid.uuid4()},{user_id},{product_start+i},{timestamps[i]},{round(random.uniform(min_amount, max_amount), 2)}\n")
    
    csv_buffer.seek(0)
    return csv_buffer.getvalue()

def test_upload_valid_csv():
    """
    Verify that a correctly formatted CSV uploads successfully, returns correct status code
    and sets the session cookie.
    """
    csv_content = generate_csv()
    files = {"file": ("test.csv", csv_content, "text/csv")}
    
    response = client.post("/upload", files=files)
    assert response.status_code == 200
    assert response.json()["message"] == "File uploaded successfully"
    assert main.SESSION_COOKIE in response.cookies
    
def test_upload_missing_columns():
    """
    Verify that missing required columns in the CSV upload is rejected to prevent 
    malformed data.
    """
    csv_content = """transaction_id,user_id,product_id,timestamp
    id1,276,312,2025-02-10 00:20:32.676577"""
    
    files = {"file": ("test.csv", csv_content, "text/csv")}
    response = client.post("/upload", files=files)
    
    assert response.status_code == 400
    assert "Invalid CSV headers" in response.json()["detail"]
    
def test_upload_missing_values():
    """
    Verify rows with missing values in the CSV upload are rejected to avoid inconcistencies
    in /summary endpoint processing. 
    """
    csv_content = """transaction_id,user_id,product_id,timestamp,transaction_amount
    id1,,312,2025-02-10 00:20:32.676577,329.58"""
    
    files = {"file": ("test.csv", csv_content, "text/csv")}
    response = client.post("/upload", files=files)
    
    assert response.status_code == 400
    assert response.json()["detail"] == "CSV contains missing values."
    
def test_upload_non_csv():
    """
    Verify that uploading a non-CSV file is rejected to prevent parser from attempting to to 
    process invalid data.
    """
    files = {"file": ("test.txt", "just some text", "text/plain")}
    response = client.post("/upload", files=files)
    
    assert response.status_code == 400
    assert response.json()["detail"] == "File extension must be .csv"

def test_summary_valid_user_with_upload():
    """
    Verify that transaction summary metrics are calculated correctly for a valid user ID and
    uploaded CSV file.
    """
    timestamps = generate_timestamps()
    csv_content = f"""transaction_id,user_id,product_id,timestamp,transaction_amount
    id1,123,1,{timestamps[0]},100.0
    id2,123,2,{timestamps[1]},200.0
    id3,123,3,{timestamps[2]},300.0"""

    
    files = {"file": ("test.csv", csv_content, "text/csv")}
    upload_response = client.post("/upload", files=files)
    assert upload_response.status_code == 200
    
    # Manually set session cookie for summary request
    client.cookies.set(main.SESSION_COOKIE, get_session_cookie(upload_response))

    summary_response = client.get("/summary/123")
    summary = summary_response.json()["summary"]
    
    assert summary["max_transaction"] == 300.0
    assert summary["min_transaction"] == 100.0
    assert summary["mean_transaction"] == 200.0
    
def test_summary_user_not_found():
    """
    Verify that API handles requests for user IDs with no matching transactions gracefully.
    """
    csv_content = generate_csv(user_id="123")
    
    files = {"file": ("test.csv", csv_content, "text/csv")}
    upload_response = client.post("/upload", files=files)
    client.cookies.set(main.SESSION_COOKIE, get_session_cookie(upload_response))
    
    response = client.get("/summary/124")  
    assert response.status_code == 404
    assert response.json()["detail"] == "No transactions found for this user in the specified date range"
    
def test_summary_no_data():
    """
    Verify the API rejects summary requests when no CSV has been uploaded in the current server.
    """
    local_client=TestClient(main.app)
    response = local_client.get("/summary/123")
    assert response.status_code == 400
    assert response.json()["detail"] == "No active data session found. Please upload CSV file first."
    

def test_large_concurrent_uploads_and_summaries():
    """
    Stress-test the API with large CSV uploads concurrently to verify data isolation via session IDs.
    """
    test_cases = [
        ("dummy_transactions_0.csv", "14"),
        ("dummy_transactions_1.csv", "587"),
        ("dummy_transactions_2.csv", "900"),
        ("dummy_transactions_3.csv", "122"),
        ("dummy_transactions_4.csv", "233"),
    ]

    def upload_and_summary(csv_filename, user_id):
        """
        Uploads a CSV and fetches the summary for a specific user_id.
        Validates that the API returns the summary metrics.
        """
        local_client = TestClient(main.app)
        csv_path = os.path.join(TRANSACTIONS_FILE_PATH, csv_filename)

        with open(csv_path, "rb") as f:
            csv_bytes = f.read()

        upload_response = local_client.post(
            "/upload",
            files={"file": (csv_filename, csv_bytes, "text/csv")}
        )

        assert upload_response.status_code == 200

        summary_response = local_client.get(f"/summary/{user_id}")
        assert summary_response.status_code == 200

        summary = summary_response.json()["summary"]

        # Sanity checks to validate correctness without strict metrics
        for key in ["max_transaction", "min_transaction", "mean_transaction"]:
            assert isinstance(summary[key], (int, float))

        assert summary["max_transaction"] >= summary["min_transaction"]
        assert summary["min_transaction"] <= summary["mean_transaction"] <= summary["max_transaction"]

        return summary

    # Run 5 upload and summary API calls in parallel to verify concurrency
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [
            executor.submit(upload_and_summary, csv_file, user_id)
            for csv_file, user_id in test_cases
        ]

        for future in as_completed(futures):
            future.result()