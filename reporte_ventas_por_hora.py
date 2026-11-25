import os
import urllib.parse
import pandas as pd
import pyodbc
from sqlalchemy import create_engine, text
from datetime import datetime, date, timedelta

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
    if not PASSWORD:
        raise ValueError("Define SPRING_DB_PWD en tu .env")
    driver = detectar_driver()
    conn_str = (
        f"DRIVER={{{driver}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={USERNAME};PWD={PASSWORD};Encrypt=no;TrustServerCertificate=yes;"
    )
    return create_engine(f"mssql+pyodbc:///?odbc_connect={urllib.parse.quote_plus(conn_str)}")

# =========================================================================
# DICCIONARIO DE ASESORES (Agregamos el 999 como SISTEMA/ALMACEN)
# =========================================================================
VENDEDORES_MAP = {
    "575": {"Nombre": "Luis Quispe", "C_vendedor": "C_575", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "895": {"Nombre": "Carlos Saguanay Cruz", "C_vendedor": "C_895", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "869": {"Nombre": "Nuria Azpilcueta Martinez", "C_vendedor": "C_869", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "INACTIVO"},
    "576": {"Nombre": "Deybi Lopez", "C_vendedor": "C_576", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "069": {"Nombre": "Felipe Valladares", "C_vendedor": "C_069", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "449": {"Nombre": "Sergio Trillo", "C_vendedor": "C_449", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "288": {"Nombre": "Manuel Mendez", "C_vendedor": "C_288", "Zona": "Trujillo", "Ubi": "NORTE", "Estado": "INACTIVO"},
    "896": {"Nombre": "Sergio Cervantes Nuñez", "C_vendedor": "C_896", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "ACTIVO"},
    "010": {"Nombre": "Carlos Malpartida", "C_vendedor": "C_010", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "361": {"Nombre": "Gladys Sanchez", "C_vendedor": "C_361", "Zona": "Trujillo", "Ubi": "NORTE", "Estado": "ACTIVO"},
    "021": {"Nombre": "Javier Solis", "C_vendedor": "C_021", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "877": {"Nombre": "Firo Valdivia llerena", "C_vendedor": "C_877", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "890": {"Nombre": "Donny Guillen Postigo", "C_vendedor": "C_890", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "042": {"Nombre": "Raúl Luperdi", "C_vendedor": "C_042", "Zona": "Trujillo", "Ubi": "NORTE", "Estado": "ACTIVO"},
    "569": {"Nombre": "Manuel Zamora", "C_vendedor": "C_569", "Zona": "Chiclayo", "Ubi": "NORTE", "Estado": "ACTIVO"},
    "296": {"Nombre": "William Campos Tuanama", "C_vendedor": "C_296", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "461": {"Nombre": "Eduardo Javier Valdiviezo Nima", "C_vendedor": "C_461", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "ACTIVO"},
    "882": {"Nombre": "Gonzalo Bejarano Alvarez", "C_vendedor": "C_882", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "401": {"Nombre": "Melissa de Flor Calsina", "C_vendedor": "C_401", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "163": {"Nombre": "Carlos Larco Chilo", "C_vendedor": "C_163", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "808": {"Nombre": "Jorge Sardon Vasquez", "C_vendedor": "C_808", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "419": {"Nombre": "Jorge Luis Angel Aquino", "C_vendedor": "C_419", "Zona": "Trujillo", "Ubi": "NORTE", "Estado": "INACTIVO"},
    "799": {"Nombre": "Edgar Taboada", "C_vendedor": "C_799", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "INACTIVO"},
    "831": {"Nombre": "Henry Bryan Payano Chavez", "C_vendedor": "C_831", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "870": {"Nombre": "Franz Perez Concha", "C_vendedor": "C_870", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "INACTIVO"},
    "001": {"Nombre": "OFICINA LIMA", "C_vendedor": "C_001", "Zona": "Ate", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "941": {"Nombre": "Freddy Alarcon Baldeon", "C_vendedor": "C_941", "Zona": "Ayacucho", "Ubi": "CENTRO", "Estado": "ACTIVO"},
    "942": {"Nombre": "Rene Ticona Coila", "C_vendedor": "C_942", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "ACTIVO"},
    "999": {"Nombre": "SISTEMA / ALMACEN", "C_vendedor": "C_999", "Zona": "Varios", "Ubi": "VARIOS", "Estado": "SISTEMA"},
    "946": {"Nombre": "Astrid Garrido Arizola", "C_vendedor": "C_946", "Zona": "Piura", "Ubi": "NORTE", "Estado": "ACTIVO"},
    "947": {"Nombre": "Jose Maco Sanchez", "C_vendedor": "C_947", "Zona": "Trujillo", "Ubi": "NORTE", "Estado": "ACTIVO"},
    "030": {"Nombre": "OFICINA AREQUIPA", "C_vendedor": "C_030", "Zona": "Arequipa", "Ubi": "SUR", "Estado": "ACTIVO"}
}

QUERY_REAL_TIME = """
SELECT
    CAST(CR.FechaEmision AS DATE) AS Fecha,
    DAY(CR.FechaEmision) AS Dia,
    MONTH(CR.FechaEmision) AS Mes,
    YEAR(CR.FechaEmision) AS Anno,
    CR.companyowner AS Cia,
    IM.linea AS Clinea,
    IM.familia AS Cfamilia,
    CD.Componente,
    CD.DescripcionComponente AS Dcomponente,
    CL.DescripcionLocal AS Dlinea,
    CF.DescripcionLocal AS DFamilia,
    IM.MarcaCodigo AS Cmarca,
    M.DescripcionLocal AS Dmarca,
    GGL.DescripcionLocal AS DGlinea,
    CL.GrupoLinea AS Glinea,

    Cantidad = SUM(CD.Cantidad * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),
    Unidad = CD.Unidad,

    montobrutoloc = SUM(CD.MontoBrutoLoc * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),
    montobrutoext = SUM(CD.MontoBrutoExt * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),
    montodescuentoloc = SUM(CD.MontoDescuentoLoc * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),
    montodescuentoext = SUM(CD.MontoDescuentoExt * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),

    montototalloc =
        SUM(CD.MontoBrutoLoc * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) -
        SUM(CD.MontoDescuentoLoc * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),

    montototalext =
        SUM(CD.MontoBrutoExt * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) -
        SUM(CD.MontoDescuentoExt * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)),

    CR.PeriodoVoucher,
    
    -- MAGIA AQUÍ: Si es NC y el vendedor está vacío, busca en la factura original. Si no, le pone 999
    COALESCE(NULLIF(LTRIM(RTRIM(CR.Vendedor)), ''), CR_REF.Vendedor, '999') AS vendedor,
    
    CR.Sucursal,
    S.DescripcionLocal AS Nsucursal,

    IM.PrecioUnitarioLocal * SUM(CD.Cantidad * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS CostoSoles,
    IM.PrecioUnitarioDolares * SUM(CD.Cantidad * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS CostoDolar,

    CR.Cliente AS cliente,
    CR.ClienteNombres AS ncliente,
    CR.SistemaVenta AS Cpago, 
    CR.TipoVenta AS NPago,
    CR.ordencompra AS NumeroOT,
    CR.AgenteVenta AS vendedorasig,
    CR.TipoVenta AS tipoventa,

    RegionMenor = CASE S.DescripcionLocal
        WHEN 'LIMA OLIVOS' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'LIMA OUTLET OLIVOS' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'PISCO' THEN 'SUCURSALES SUR CHICO'
        WHEN 'TRUJILLO' THEN 'SUCURSALES NORTE'
        WHEN 'AREQUIPA' THEN 'SUCURSALES SUR'
        WHEN 'LIMA' THEN 'SUCURSALES CENTRO'
        WHEN 'TRUJILLO 2' THEN 'SUCURSALES NORTE'
        WHEN 'CUZCO-TRASAN' THEN 'SUCURSALES SUR'
        WHEN 'LIMA-ARRIOLA' THEN 'SUCURSALES CENTRO'
        WHEN 'SANTA ANITA' THEN 'SUCURSALES CENTRO'
        WHEN 'CALLAO' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'PIURA OUTLET' THEN 'SUCURSALES NORTE'
        WHEN 'JULIACA' THEN 'SUCURSALES SUR'
        WHEN 'ESPINAR' THEN 'SUCURSALES SUR'
        WHEN 'CUZCO' THEN 'SUCURSALES SUR'
        WHEN 'CHICLAYO' THEN 'SUCURSALES NORTE'
        WHEN 'PIURA' THEN 'SUCURSALES NORTE'
        WHEN 'LIMA-PRIALE' THEN 'SUCURSALES CENTRO'
        WHEN 'CHINCHA' THEN 'SUCURSALES SUR CHICO'
        ELSE 'OTROS'
    END,

    RegionMayor = CASE GM.DescripcionLocal
        WHEN 'LIMA' THEN 'CENTRO'
        WHEN 'NORTE' THEN 'NORTE'
        WHEN 'SUR' THEN 'SUR'
        ELSE 'OTROS'
    END

FROM IN_ComprobanteDetalle CD WITH(NOLOCK)
INNER JOIN IN_Comprobante CR WITH(NOLOCK)
    ON CD.UnidadReplicacion = CR.UnidadReplicacion
    AND CD.companyowner = CR.companyowner
    AND CD.Comprobante = CR.Comprobante

-- EL CRUCE SALVADOR: Busca la factura original si es Nota de Crédito
LEFT JOIN IN_Comprobante CR_REF WITH(NOLOCK)
    ON CR.TipoComprobante = 'NC' 
    AND CR.ComprobanteRelacionado = CR_REF.Comprobante

INNER JOIN WH_ItemMast IM WITH(NOLOCK)
    ON CD.Componente = IM.Item

LEFT JOIN WH_Marcas M WITH(NOLOCK)
    ON IM.MarcaCodigo = M.MarcaCodigo

INNER JOIN WH_ClaseLinea CL WITH(NOLOCK)
    ON IM.Linea = CL.Linea

INNER JOIN WH_ClaseFamilia CF WITH(NOLOCK)
    ON CF.Linea = IM.Linea
    AND CF.Familia = IM.Familia

INNER JOIN WH_ClaseGrupoLinea GGL WITH(NOLOCK)
    ON CL.GrupoLinea = GGL.GrupoLinea

LEFT JOIN AC_Sucursal S WITH(NOLOCK)
    ON CR.Sucursal = S.Sucursal

LEFT JOIN AC_SucursalGrupo SG WITH(NOLOCK)
    ON S.SucursalGrupo = SG.SucursalGrupo

LEFT JOIN AC_SucursalGrupoMAYOR GM WITH(NOLOCK)
    ON SG.SucursalGrupoMayor = GM.SucursalGrupoMayor

WHERE
    CD.TipoComponente = 'A'
    AND IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
    AND CR.FechaEmision >= :fecha_inicio 
    AND CR.FechaEmision < :fecha_fin

GROUP BY
    CAST(CR.FechaEmision AS DATE),
    DAY(CR.FechaEmision), MONTH(CR.FechaEmision), YEAR(CR.FechaEmision),
    CR.companyowner, CR.PeriodoVoucher,
    IM.linea, IM.familia, CD.Componente, CD.DescripcionComponente,
    CL.DescripcionLocal, CF.DescripcionLocal, IM.MarcaCodigo, M.DescripcionLocal,
    GGL.DescripcionLocal, CL.GrupoLinea, CD.Unidad,
    COALESCE(NULLIF(LTRIM(RTRIM(CR.Vendedor)), ''), CR_REF.Vendedor, '999'), 
    CR.Sucursal, S.DescripcionLocal,
    IM.PrecioUnitarioLocal, IM.PrecioUnitarioDolares,
    CR.Cliente, CR.ClienteNombres, CR.SistemaVenta, CR.TipoVenta, CR.ordencompra, CR.AgenteVenta,
    SG.DescripcionLocal, GM.DescripcionLocal;
"""

def generar_reporte(fecha_inicio, fecha_fin, nombre_reporte):
    print(f"\nExtrayendo datos para: {nombre_reporte}...")
    engine = crear_engine()
    
    try:
        with engine.connect() as conn:
            df = pd.read_sql(
                text(QUERY_REAL_TIME), 
                conn, 
                params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin}
            )
        
        if df.empty:
            print("⚠️ No hay ventas registradas en este período.")
            return

        # 1. Limpieza profunda del código de vendedor
        # Reemplazamos nulos, quitamos los .0 si vienen como float, y rellenamos con ceros a la izquierda
        df['vendedor'] = df['vendedor'].fillna('999').astype(str).str.replace('.0', '', regex=False).str.strip()
        df.loc[df['vendedor'].isin(['', 'NAN', 'NONE', 'NULL']), 'vendedor'] = '999'
        df['vendedor'] = df['vendedor'].str.zfill(3)

        # 2. Aplicar el diccionario
        df['Nvendedor'] = df['vendedor'].apply(lambda x: VENDEDORES_MAP.get(x, {}).get('Nombre', 'No Registrado'))
        df['C_vendedor'] = df['vendedor'].apply(lambda x: VENDEDORES_MAP.get(x, {}).get('C_vendedor', ''))
        df['Zona'] = df['vendedor'].apply(lambda x: VENDEDORES_MAP.get(x, {}).get('Zona', 'N/A'))
        df['Ubi'] = df['vendedor'].apply(lambda x: VENDEDORES_MAP.get(x, {}).get('Ubi', 'N/A'))
        df['Estado'] = df['vendedor'].apply(lambda x: VENDEDORES_MAP.get(x, {}).get('Estado', 'N/A'))
        
        # 3. Nueva columna Categoría
        df['Categoria'] = 'REPUESTOS'

        # Limpiar nulos generales para el Excel
        df = df.fillna(" - ")
        
        # 4. Guardar en Excel
        nombre_archivo = f"{nombre_reporte}.xlsx"
        df.to_excel(nombre_archivo, index=False)
        
        print(f"✅ ¡Éxito! Archivo guardado como: {nombre_archivo}")
        print(f"📊 Registros extraídos: {len(df)}")

    except Exception as e:
        print(f"❌ Error ejecutando {nombre_reporte}: {e}")

if __name__ == "__main__":
    hoy = date.today()
    
    # REPORTE DEL DÍA
    generar_reporte(
        hoy.strftime('%Y-%m-%d'), 
        (hoy + timedelta(days=1)).strftime('%Y-%m-%d'), 
        f"Ventas_TiempoReal_Diaria_Repuestos_{hoy.strftime('%Y-%m-%d')}"
    )

    # REPORTE DEL MES
    inicio_mes = hoy.replace(day=1)
    if hoy.month == 12:
        fin_mes = date(hoy.year + 1, 1, 1)
    else:
        fin_mes = date(hoy.year, hoy.month + 1, 1)
        
    generar_reporte(
        inicio_mes.strftime('%Y-%m-%d'), 
        fin_mes.strftime('%Y-%m-%d'), 
        f"Ventas_TiempoReal_Mensual_Repuestos_{hoy.strftime('%Y-%m')}"
    )