FROM node:22-alpine AS build
WORKDIR /srv
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM nginx:1.29-alpine
COPY infra/nginx/app.inc infra/nginx/http.conf infra/nginx/https.conf /etc/nginx/
RUN rm /etc/nginx/conf.d/default.conf
COPY infra/nginx/choose.sh /docker-entrypoint.d/50-choose.sh
COPY --from=build /srv/dist /usr/share/nginx/html
