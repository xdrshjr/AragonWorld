# syntax=docker/dockerfile:1

# 前端就地构建，宿主机不需要 node/npm。一个 build 阶段产出两套产物，
# 再用两个运行 target 让 play 与 admin 各自只带自己的目录，nginx 默认
# root（/usr/share/nginx/html）与 deploy/web.conf 都不用改。
# 执行 `npm run build` 会先跑 tsc --noEmit，类型错误在构建期就失败。
# 注意 stage 顺序：最后一个 stage（admin）就是默认 target，不带 --target
# 构建出来的是管理端镜像。play 必须显式 --target game。
FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.config.mjs ./
COPY apps ./apps
COPY packages ./packages
RUN npm run build

FROM nginx:1.28-alpine AS game
COPY --from=build /src/dist/game/ /usr/share/nginx/html/

FROM nginx:1.28-alpine AS admin
COPY --from=build /src/dist/admin/ /usr/share/nginx/html/
