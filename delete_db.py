"""Delete database file"""
import os

db_file = "news_brief.db"

if os.path.exists(db_file):
    os.remove(db_file)
    print(f"Database file deleted: {db_file}")
else:
    print(f"Database file does not exist: {db_file}")

