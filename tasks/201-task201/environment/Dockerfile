FROM ccw/amber:latest
WORKDIR /app

COPY assets/ /app/environment/assets/
COPY assets/inputs/ /opt/ccw-public/inputs/
COPY assets/native-execution-contract.json /opt/ccw-public/native-execution-contract.json
RUN rm -rf /app/environment/assets/wheels /app/environment/assets/runtime
