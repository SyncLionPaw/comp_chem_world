FROM ccw/zeolite-science:latest
WORKDIR /app

COPY assets/inputs/ /opt/zeolite-public/inputs/
COPY assets/public/ /opt/zeolite-public/public/
RUN cp -r /opt/zeolite-public/inputs /app/inputs \
 && cp -r /opt/zeolite-public/public /app/public
