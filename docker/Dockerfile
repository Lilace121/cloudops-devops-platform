FROM eclipse-temurin:21-jre-alpine@sha256:5d7689f47d670aca766b9503a70bccc2d73b4eb9221ae8f714ae958313c4ce70

RUN apk --no-cache upgrade busybox busybox-binsh ssl_client libcrypto3 libssl3 openssl sqlite-libs

LABEL org.opencontainers.image.source="https://github.com/Lilace121/cloudops-devops-platform"

WORKDIR /app

COPY app/cloudops-demo/target/cloudops-demo-1.0.jar app.jar

EXPOSE 8081

ENTRYPOINT ["java","-jar","app.jar"]
