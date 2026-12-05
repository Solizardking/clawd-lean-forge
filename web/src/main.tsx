import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DynamicProvider } from "@dynamic-labs-sdk/react-hooks";

import App from "./App";
import { WaasBootstrap } from "./auth";
import { dynamicClient } from "./dynamicClient";
import "./styles.css";

const queryClient = new QueryClient();

// QueryClientProvider must wrap DynamicProvider.
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <DynamicProvider client={dynamicClient}>
        <WaasBootstrap />
        <App />
      </DynamicProvider>
    </QueryClientProvider>
  </StrictMode>,
);
