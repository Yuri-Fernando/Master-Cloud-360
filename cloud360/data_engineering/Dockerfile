# Azure & Databricks Engineering Lab: thin layer over Argus' Spark + Delta image (Argus owns the base:
# migration/docker/Dockerfile.spark-delta -> argus-spark-delta:3.5, Spark 3.5.3, delta-spark 3.2.1, Java 17).
# Adds only what the lab needs and the base lacks: pandas/pyarrow (pandas API on Spark, Arrow), fastavro
# (Avro reader/writer schema tests) and the spark-avro data source jar matching Spark 3.5.3 / Scala 2.12.
# Built once with network; every lab run uses --network none.
FROM argus-spark-delta:3.5

RUN pip install --no-cache-dir pandas==2.2.3 pyarrow==17.0.0 fastavro==1.9.7 numpy==1.26.4

ARG AVRO_JAR=spark-avro_2.12-3.5.3.jar
ARG AVRO_URL=https://repo1.maven.org/maven2/org/apache/spark/spark-avro_2.12/3.5.3
RUN python3 - <<'EOF'
import hashlib, urllib.request, pathlib, pyspark
jar = "spark-avro_2.12-3.5.3.jar"
base = "https://repo1.maven.org/maven2/org/apache/spark/spark-avro_2.12/3.5.3/"
data = urllib.request.urlopen(base + jar, timeout=60).read()
expected = urllib.request.urlopen(base + jar + ".sha1", timeout=60).read().decode().split()[0]
assert hashlib.sha1(data).hexdigest() == expected, "spark-avro checksum mismatch"
target = pathlib.Path(pyspark.__file__).parent / "jars" / jar
target.write_bytes(data)
print(jar, hashlib.sha256(data).hexdigest())
EOF

WORKDIR /lab
