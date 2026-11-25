import os
import urllib.parse
import pandas as pd
import pyodbc
from sqlalchemy import create_engine, text

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

SERVER = "172.16.70.51,1433"
DATABASE = "Spring"
USERNAME = "uvis"
PASSWORD = os.getenv("SPRING_DB_PWD", "")

def detectar_driver():
    drivers = [d for d in pyodbc.drivers() if "SQL Server" in d]
    for preferido in ["ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server"]:
        if preferido in drivers:
            return preferido
    return drivers[0]

def crear_engine():
    driver = detectar_driver()
    conn_str = (
        f"DRIVER={{{driver}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={USERNAME};PWD={PASSWORD};Encrypt=no;TrustServerCertificate=yes;"
    )
    return create_engine(f"mssql+pyodbc:///?odbc_connect={urllib.parse.quote_plus(conn_str)}")

def ver_columnas_vendedor():
    engine = crear_engine()
    with engine.connect() as conn:
        print("--- COLUMNAS DE LA TABLA CO_Vendedor ---")
        q = text("""
            SELECT COLUMN_NAME AS Columna, DATA_TYPE AS Tipo 
            FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_NAME = 'CO_Vendedor'
            ORDER BY ORDINAL_POSITION
        """)
        df = pd.read_sql(q, conn)
        print(df.to_string(index=False))

if __name__ == "__main__":
    ver_columnas_vendedor()