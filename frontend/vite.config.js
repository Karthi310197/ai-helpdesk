// import react from '@vitejs/plugin-react'
// import { defineConfig } from 'vite'

// // https://vite.dev/config/
// // export default defineConfig({
// //   devtools: {
// //     // Remove this `apply` property to enable devtools for build as well
// //     apply: 'serve',
// //   },
// //   plugins: [react()],
// // })
// export default defineConfig({
//   plugins: [react()],
//   server: {
//     host: "0.0.0.0",
//     allowedHosts: [
//       "beverages-forgotten-stars-bean.trycloudflare.com"
//     ]
//   }
// })


import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    allowedHosts: [
     "thing-witnesses-ali-tropical.trycloudflare.com" 
    ],
    proxy: {
      "/auth": {
        target: "http://localhost:8000",
        changeOrigin: true
      },
      "/users": {
        target: "http://localhost:8000",
        changeOrigin: true
      },
      "/tickets": {
        target: "http://localhost:8000",
        changeOrigin: true
      },
      "/help": {
        target: "http://localhost:8000",
        changeOrigin: true
      }
    }
  }
})
