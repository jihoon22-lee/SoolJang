import { lazy, Suspense, useState } from "react";
import { Navigate, Route, Routes } from "react-router";
import { AppShell, type ShellQuickActions } from "@/components/AppShell";
import { AuthGate } from "@/components/AuthGate";
import { HomePage } from "@/pages/HomePage";

const CellarPage = lazy(() =>
  import("@/pages/CellarPage").then((m) => ({ default: m.CellarPage })),
);
const ProductDetailPage = lazy(() =>
  import("@/pages/ProductDetailPage").then((m) => ({ default: m.ProductDetailPage })),
);
const TastingLogPage = lazy(() =>
  import("@/pages/TastingLogPage").then((m) => ({ default: m.TastingLogPage })),
);
const InsightsWishPage = lazy(() =>
  import("@/pages/InsightsWishPage").then((m) => ({ default: m.InsightsWishPage })),
);
const SettingsPage = lazy(() =>
  import("@/pages/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);

const QuickIntakeDrawer = lazy(() =>
  import("@/components/drawers/QuickIntakeDrawer").then((m) => ({ default: m.QuickIntakeDrawer })),
);
const QuickTastingDrawer = lazy(() =>
  import("@/components/drawers/QuickTastingDrawer").then((m) => ({
    default: m.QuickTastingDrawer,
  })),
);
const SommelierDrawer = lazy(() =>
  import("@/components/drawers/SommelierDrawer").then((m) => ({ default: m.SommelierDrawer })),
);
const StoreScanDrawer = lazy(() =>
  import("@/components/drawers/StoreScanDrawer").then((m) => ({ default: m.StoreScanDrawer })),
);

function RouteFallback() {
  return (
    <div className="space-y-4 py-6" aria-busy="true">
      <div className="h-8 w-44 animate-pulse rounded-xl bg-[var(--surface-raised)]" />
      <div className="h-36 animate-pulse rounded-2xl bg-[var(--surface-raised)]" />
    </div>
  );
}

export function App() {
  const [tastingOpen, setTastingOpen] = useState(false);
  const [tastingBottleId, setTastingBottleId] = useState<string | null>(null);
  const [tastingProductId, setTastingProductId] = useState<string | null>(null);

  const [intakeOpen, setIntakeOpen] = useState(false);
  const [intakePrefill, setIntakePrefill] = useState<
    | {
        existingProductId?: string;
        existingSkuId?: string;
        unitPaidPrice?: string;
        name?: string | null;
        barcode?: string | null;
        volume_ml?: number | null;
        abv?: string | null;
        country?: string | null;
      }
    | undefined
  >(undefined);

  const [sommelierOpen, setSommelierOpen] = useState(false);
  const [scanOpen, setScanOpen] = useState(false);

  const openPourForBottle = (bottleId: string) => {
    setTastingProductId(null);
    setTastingBottleId(bottleId);
    setTastingOpen(true);
  };

  const openPourForBarProduct = (productId: string) => {
    setTastingBottleId(null);
    setTastingProductId(productId);
    setTastingOpen(true);
  };

  const quickActions: ShellQuickActions = {
    openQuickPour: () => {
      setTastingBottleId(null);
      setTastingProductId(null);
      setTastingOpen(true);
    },
    openQuickIntake: () => {
      setIntakePrefill(undefined);
      setIntakeOpen(true);
    },
    openSommelier: () => setSommelierOpen(true),
    openBarcodeScan: () => setScanOpen(true),
  };

  return (
    <AuthGate>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route element={<AppShell quickActions={quickActions} />}>
            <Route
              index
              element={<HomePage quickActions={quickActions} onPourBottle={openPourForBottle} />}
            />
            <Route path="/cellar" element={<CellarPage quickActions={quickActions} />} />
            <Route
              path="/cellar/:productId"
              element={
                <ProductDetailPage
                  onPourBottle={openPourForBottle}
                  onPourBarProduct={openPourForBarProduct}
                />
              }
            />
            <Route
              path="/tastings"
              element={<TastingLogPage onOpenQuickPour={quickActions.openQuickPour} />}
            />
            <Route path="/insights" element={<InsightsWishPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </Suspense>

      <Suspense fallback={null}>
        {tastingOpen && (
          <QuickTastingDrawer
            open={tastingOpen}
            onOpenChange={setTastingOpen}
            initialBottleId={tastingBottleId}
            initialProductId={tastingProductId}
          />
        )}
        {intakeOpen && (
          <QuickIntakeDrawer
            open={intakeOpen}
            onOpenChange={setIntakeOpen}
            {...(intakePrefill ? { prefill: intakePrefill } : {})}
          />
        )}
        {sommelierOpen && (
          <SommelierDrawer
            open={sommelierOpen}
            onOpenChange={setSommelierOpen}
            onPourBottle={openPourForBottle}
          />
        )}
        {scanOpen && (
          <StoreScanDrawer
            open={scanOpen}
            onOpenChange={setScanOpen}
            onRegisterPrefill={(prefill) => {
              setIntakePrefill(prefill);
              setIntakeOpen(true);
            }}
          />
        )}
      </Suspense>
    </AuthGate>
  );
}
