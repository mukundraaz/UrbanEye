FROM node:20-alpine AS build

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY 99-print-urls.sh /docker-entrypoint.d/99-print-urls.sh
RUN sed -i 's/\r$//' /docker-entrypoint.d/99-print-urls.sh \
    && chmod +x /docker-entrypoint.d/99-print-urls.sh
EXPOSE 80
