from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Cookie
from fastapi.responses import JSONResponse
from io import StringIO
import pandas as pd
from datetime import datetime, timedelta
import uvicorn
import uuid
import os
from typing import Optional

app = FastAPI()

# Strict headers required for all uploaded CSVs
HEADERS = {"transaction_id", "user_id", "product_id", "timestamp", "transaction_amount"}

# Cookie key to bind user session to a specific uploaded dataset
SESSION_COOKIE="session_id"

# Directory for storing uploaded data in isolated parquet files 
UPLOAD_DIR="/tmp/csv_data"
if not os.path.exists(UPLOAD_DIR):
	os.makedirs(UPLOAD_DIR)

def get_session_id(session_id: Optional[str]=Cookie(None)):
	"""
	Retrieve session ID stored in user's cookies.

	This is used to provide per-user dataset isolation without a database. If the cookie
	does not exist, the user must upload their CSV file first.
	"""
	if not session_id:
		raise HTTPException(
			status_code=400,
			detail="No active data session found. Please upload CSV file first."
		)
	return session_id

@app.post("/upload")
async def upload(file: UploadFile=File(...)):
	"""
	Stores validated CSV upload as a parquet file and assigns a uniqure session ID.
	Parquet file stored for faster querying and processing of large datasets.
	Returns a session cookie to identify user's dataset in /summary endpoint.
	"""
	if not file.filename.lower().endswith(".csv"):
		raise HTTPException(status_code=400, detail="File extension must be .csv")

	
	try:
		content = await file.read()
		df = pd.read_csv(StringIO(content.decode("utf-8")))
	except Exception:
		raise HTTPException(status_code=400, detail="Unable to parse CSV file.")
	
	# Enforce a strict header check to avoid mismatches
	if set(df.columns) != HEADERS:
		raise HTTPException(status_code=400, detail=f"Invalid CSV headers. Expected: {HEADERS}")

	# Missing fields can indicate corrupted data
	if (df.isna().any().any()):
		raise HTTPException(status_code=400, detail="CSV contains missing values.")
	
	# Convert timestamp column to datetime for easier comparisons in /summary endpoint
	df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
	
	# Unique session ID for each upload provides a concurency safe way to isolate the user data
	session_id=str(uuid.uuid4())
	temp_file_path=os.path.join(UPLOAD_DIR, f"{session_id}.parquet")

	try:
		df.to_parquet(temp_file_path, compression="gzip")
	except Exception:
		raise HTTPException(status_code=500, detail="Failed to save uploaded CSV.")
	
	response=JSONResponse(content={"message": "File uploaded successfully"})
	response.set_cookie(
		key=SESSION_COOKIE,
		value=session_id,
		httponly=True,
	)
	return response

@app.get("/summary/{user_id}")
async def summary(user_id: str, session_id: str=Depends(get_session_id), time_frame: int=30):
	"""
	Calculate summary statistics (max, min, mean transaction amount) for a given user_id
	Default of 30 days is set as an arbitrary date range from today's date.
	"""
	file_path=os.path.join(UPLOAD_DIR, f"{session_id}.parquet")

	if not os.path.exists(file_path):
		raise HTTPException(status_code=400,detail="No active data session found. Please upload CSV file first.")
	
	try:
		df=pd.read_parquet(file_path)
	except Exception:
		# Indicicates corrupted parquet file
		raise HTTPException(status_code=500,detail="Failed to read uploaded data")
	
	# Convert user_id to string to avoid mismatched types between input and stored user IDs
	df=df.copy()
	df["user_id"]=df["user_id"].astype(str)

	end_date=datetime.now()
	start_date=end_date-timedelta(days=time_frame)
	
	user_data = df[
		(df["user_id"] == user_id)
		& (df["timestamp"] >= start_date)
		& (df["timestamp"] <= end_date)
	]

	if user_data.empty:
		raise HTTPException(status_code=404,detail="No transactions found for this user in the specified date range")
	summary_stats = {
        "max_transaction": float(user_data["transaction_amount"].max()),
        "min_transaction": float(user_data["transaction_amount"].min()),
        "mean_transaction": float(user_data["transaction_amount"].mean()),
    }
	
	return {"summary": summary_stats}

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)