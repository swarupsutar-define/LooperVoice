import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  allowedDevOrigins: [
    "enlargement-arrive-aud-blue.trycloudflare.com",
  ],
  async rewrites() {
    return [
      {
        source: "/admin/:path*",
        destination: `${process.env.API_BASE_URL || "http://localhost:8000"}/admin/:path*`,
      },
      {
        source: "/recordings/:path*",
        destination: `${process.env.API_BASE_URL || "http://localhost:8000"}/recordings/:path*`,
      },
    ];
  },
};

export default nextConfig;
