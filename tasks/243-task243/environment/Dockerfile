FROM ccw/co2:latest
WORKDIR /app
USER 0:0

COPY --chown=0:0 assets/ /app/inputs/
COPY --chown=0:0 assets/ /opt/co2-public/inputs/
COPY --chown=0:0 assets/contracts/ /opt/co2-public/

RUN rm -rf /app/inputs/wheels /opt/co2-public/inputs/wheels /app/inputs/dependencies /opt/co2-public/inputs/dependencies /app/inputs/contracts /opt/co2-public/inputs/contracts

ARG PUBLIC_SPEC
LABEL co2dl17.case_id="case-04-vibrational-isotope-identifiability" co2dl17.public_spec="${PUBLIC_SPEC}"

RUN rm -rf /opt/co2-public/inputs/contracts \
 && chmod -R a-w /opt/co2-public \
 && chmod -R a+rX /opt/co2-public /app/inputs

RUN test -x /usr/local/bin/claude && claude --version
