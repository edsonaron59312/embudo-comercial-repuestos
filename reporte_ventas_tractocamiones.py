import os
import urllib.parse
import pandas as pd
import pyodbc
from sqlalchemy import create_engine, text
from datetime import datetime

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

def generar_reporte_vehiculos_completo():
    print("Conectando a la base de datos...")
    engine = crear_engine()

    query = text("""
        SELECT 
            c.FechaEmision AS [Fecha_Venta],
            p.Documento AS [RUC_Cliente],
            p.NombreCompleto AS [Cliente],
            
            -- Datos del Documento de Venta
            c.TipoComprobante AS [Tipo_Doc],
            c.SerieDocumento AS [Serie],
            c.NumeroDocumento AS [Numero],
            
            -- Datos del Vehículo
            i.DescripcionLocal AS [Descripcion_Item],
            i.Modelo AS [Modelo],
            i.MarcaCodigo AS [Codigo_Marca],
            
            -- Cantidades y Dinero
            d.Cantidad AS [Cantidad_Unidades],
            d.PrecioBase AS [Precio_Unitario],
            d.MontoTotalLoc AS [Monto_Total_Soles],
            
            -- Vendedor
            c.Vendedor AS [Cod_Vendedor]
            
        FROM dbo.IN_ComprobanteDetalle d
        INNER JOIN dbo.IN_Comprobante c 
            ON d.Comprobante = c.Comprobante
        INNER JOIN dbo.PersonaMast p 
            ON c.Cliente = p.Persona
        INNER JOIN dbo.WH_ItemMast i 
            ON d.Componente = i.Item
        WHERE 
            -- 1. Que sea un vehículo pesado
            (
                i.DescripcionLocal LIKE '%TRACTOCAMION%' 
                OR i.DescripcionLocal LIKE '%CABEZAL%'
                OR i.DescripcionLocal LIKE '%VOLQUETE%'
                OR i.DescripcionLocal LIKE '%CISTERNA%'
                OR i.DescripcionLocal LIKE '%HORMIGONERA%'
            )
            -- 2. Excluir repuestos
            AND i.DescripcionLocal NOT LIKE '%PORTA%'
            AND i.DescripcionLocal NOT LIKE '%TAPA%'
            AND i.DescripcionLocal NOT LIKE '%PERNO%'
            AND i.DescripcionLocal NOT LIKE '%FARO%'
            AND i.DescripcionLocal NOT LIKE '%CONECTOR%'
            AND i.DescripcionLocal NOT LIKE '%EJE%'
            AND i.DescripcionLocal NOT LIKE '%REPUESTO%'
            AND i.DescripcionLocal NOT LIKE '%FILTRO%'
            AND i.DescripcionLocal NOT LIKE '%STICKER%'
            
            -- 3. Excluir camionetas
            AND i.DescripcionLocal NOT LIKE '%CAMIONETA%'
            AND i.DescripcionLocal NOT LIKE '%PICK UP%'
            
            -- 4. Solo montos altos
            AND d.MontoTotalLoc > 100000 
            
        ORDER BY c.FechaEmision DESC;
    """)

    print("Generando reporte comercial de vehículos...")
    
    try:
        with engine.connect() as conn:
            df = pd.read_sql(query, conn)
        
        if df.empty:
            print("\n⚠️ No se encontraron ventas con este filtro.")
            return

        df = df.fillna(" - ")
        
        if 'Fecha_Venta' in df.columns:
            df['Fecha_Venta'] = pd.to_datetime(df['Fecha_Venta']).dt.strftime('%d/%m/%Y')

        fecha_hoy = datetime.now().strftime("%Y-%m-%d_%H%M")
        nombre_archivo = f"Reporte_Vehiculos_Comercial_{fecha_hoy}.xlsx"
        
        df.to_excel(nombre_archivo, index=False)
        
        print(f"\n✅ ¡Éxito! Se extrajeron {len(df)} registros.")
        print(f"💾 Archivo guardado como: {nombre_archivo}")

    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    generar_reporte_vehiculos_completo()