"""Physical-file readback under table=... directories; synthetic data only."""
from pathlib import Path
import tempfile,unittest
import duckdb
from src.gold.publication import verify_parquet,PublicationIntegrityError

class PhysicalParquetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=Path(self.tmp.name)/'table=dim_course';p.mkdir();self.file=p/'part-00000.parquet'
        self.db=duckdb.connect(':memory:');self.addCleanup(self.db.close)
        self.db.execute('create schema gold');self.db.execute("create table gold.dim_course as select * from (values (1::bigint,'synthetic'),(1::bigint,'synthetic'),(NULL::bigint,NULL::varchar)) t(n,label)")
        self.entry={'rows':3,'schema':[{'name':'n','type':'BIGINT'},{'name':'label','type':'VARCHAR'}]}
    def export(self,sql):self.db.execute('copy ('+sql+') to ? (format parquet)',[str(self.file)])
    def test_partition_directory_does_not_add_data_columns(self):
        self.export('select * from gold.dim_course')
        self.assertEqual(len(self.db.execute('describe select * from read_parquet(?)',[str(self.file)]).fetchall()),3)
        verify_parquet(self.db,self.file,'dim_course',self.entry)
    def test_actual_extra_column_is_still_rejected(self):
        self.export('select *, 7 as actual_extra from gold.dim_course')
        with self.assertRaisesRegex(PublicationIntegrityError,'schema'):verify_parquet(self.db,self.file,'dim_course',self.entry)
    def test_same_schema_and_count_with_changed_rows_is_rejected(self):
        self.export("select n,coalesce(label,'changed') as label from gold.dim_course")
        with self.assertRaisesRegex(PublicationIntegrityError,'data differs'):verify_parquet(self.db,self.file,'dim_course',self.entry)
