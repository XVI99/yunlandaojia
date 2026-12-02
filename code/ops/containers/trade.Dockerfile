FROM eclipse-temurin:11-jre-jammy
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 yunlan && useradd --uid 10001 --gid yunlan --create-home yunlan
WORKDIR /app
COPY jzo2o-code/jzo2o-trade/target/jzo2o-trade.jar /app/trade.jar
USER 10001:10001
EXPOSE 11505
ENTRYPOINT ["java", "-jar", "/app/trade.jar"]
