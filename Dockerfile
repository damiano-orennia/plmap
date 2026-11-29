# Built and tested 22 Nov 2026 (tests pass inside the image). One image for every step: `docker run IMAGE all -c config/PA/PA.yaml --county franklin --workers 0`.
# rasterio, shapely and pyproj wheels bundle GDAL/GEOS/PROJ, so no system GDAL; rasterio still needs libexpat1.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY . .
ENV PYTHONPATH=/app
# MAPILLARY_TOKEN (optional) comes from the job's secret store at run time; never bake it into the image.
ENTRYPOINT ["python", "-m", "plmap"]
