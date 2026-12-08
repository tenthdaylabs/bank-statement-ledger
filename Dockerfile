FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY bankledger ./bankledger
RUN pip install --no-cache-dir . && useradd -m bankledger && mkdir /data && chown bankledger /data
USER bankledger
VOLUME /data
EXPOSE 8766
# The app, with your accounts, layouts and statements kept in the mounted /data folder:
#   docker run --rm -p 127.0.0.1:8766:8766 -v "$PWD/bankledger-data:/data" bankledger
# then open http://127.0.0.1:8766. Inside the container it listens on all addresses so the port mapping works;
# the -p 127.0.0.1:... part keeps it reachable from this computer only.
# Command line instead:
#   docker run --rm -v "$PWD:/work" bankledger convert /work/statement.pdf --data /data --out /work/out --yes
ENTRYPOINT ["bankledger"]
CMD ["app", "--data", "/data", "--host", "0.0.0.0", "--no-browser"]
