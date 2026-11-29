import { useState } from "react";
import { Navigate, Route, Routes } from "react-router";
import { AppShell, type ShellQuickActions } from "@/components/AppShell";
import { AuthGate } from "@/components/AuthGate";
import { QuickIntakeDrawer } from "@/components/drawers/QuickIntakeDrawer";
import { QuickTastingDrawer } from "@/components/drawers/QuickTastingDrawer";
import { SommelierDrawer } from "@/components/drawers/SommelierDrawer";
import { StoreScanDrawer } from "@/components/drawers/StoreScanDrawer";
import { CellarPage } from "@/pages/CellarPage";
import { HomePage } from "@/pages/HomePage";
import { InsightsWishPage } from "@/pages/InsightsWishPage";
import { ProductDetailPage } from "@/pages/ProductDetailPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TastingLogPage } from "@/pages/TastingLogPage";

export function App() {
  const [tastingOpen, setTastingOpen] = useState(false);
  const [tastingBottleId, setTastingBottleId] = useState<string | null>(null);
  const [tastingProductId, setTastingProductId] = useState<string | null>(null);

  const [intakeOpen, setIntakeOpen] = useState(false);
  const [intakePrefill, setIntakePrefill] = useState<
    { name?: string | null; barcode?: string | null } | undefined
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

      <QuickTastingDrawer
        open={tastingOpen}
        onOpenChange={setTastingOpen}
        initialBottleId={tastingBottleId}
        initialProductId={tastingProductId}
      />
      <QuickIntakeDrawer
        open={intakeOpen}
        onOpenChange={setIntakeOpen}
        {...(intakePrefill ? { prefill: intakePrefill } : {})}
      />
      <SommelierDrawer
        open={sommelierOpen}
        onOpenChange={setSommelierOpen}
        onPourBottle={openPourForBottle}
      />
      <StoreScanDrawer
        open={scanOpen}
        onOpenChange={setScanOpen}
        onRegisterPrefill={(prefill) => {
          setIntakePrefill(prefill);
          setIntakeOpen(true);
        }}
      />
    </AuthGate>
  );
}
