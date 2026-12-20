from app.core.database import initialize_schema


if __name__ == "__main__":
    initialize_schema()
    print("database_initialized")
