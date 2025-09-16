from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
import configparser


config = configparser.ConfigParser()
config.read('config/config.ini', encoding='utf-8')
server = config.get('database', 'server')
port = config.get('database', 'port')
database = config.get('database', 'database')
user = config.get('database', 'user')
password = config.get('database', 'password')

# Database connection string
DB_STRING = f"postgresql://{user}:{password}@{server}:{port}/{database}"

def insert_db(tittle, company, upload_date, crawler_date):
    # Create a database engine
    engine = create_engine(DB_STRING, echo=False)
    try:
        inspector = inspect(engine)
        # Check if the table 'mops' exists, if not create it
        if not inspector.has_table('mops'):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE mops (
                        uid uuid DEFAULT gen_random_uuid(),
                        tittle VARCHAR(255) NOT NULL,
                        company VARCHAR(255) NOT NULL,
                        upload_date DATE NOT NULL,
                        crawler_date DATE NOT NULL,
                        going VARCHAR(10) NOT NULL,
                        PRIMARY KEY (tittle, upload_date)
                    )
                """))
                conn.commit()
    except Exception as e:
        raise Exception(f"Error creating table: {e}")
    # Insert data into the database
    with engine.connect() as conn: 
        try:
            conn.execute(text("""
                INSERT INTO mops (tittle, company, upload_date, crawler_date, going)
                VALUES (:tittle, :company, :upload_date, :crawler_date, :going)
            """), {
                'tittle': tittle,
                'company': company,
                'upload_date': upload_date,
                'crawler_date': crawler_date,
                'going': '0'
            })
            conn.commit()
        except IntegrityError as e:
            raise
        except Exception as e:
            raise Exception(f"Error inserting data: {e}")