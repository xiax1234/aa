/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    const base = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
    const dest = base.replace(/\/+$/, "");
    return [{ source: "/api/:path*", destination: `${dest}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          {
            key: "Content-Security-Policy",
            value: [
              "frame-ancestors 'self'",
              "http://apaas-prod.definesys.cn:30679",
              "https://apaas-prod.definesys.cn:30679",
              "http://apaas-prod.definesys.cn",
              "https://apaas-prod.definesys.cn",
              "http://localhost:3000",
              "http://127.0.0.1:3000",
            ].join(" "),
          },
        ],
      },
    ];
  },
};

export default nextConfig;
