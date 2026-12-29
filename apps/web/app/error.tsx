"use client";

import { Centered } from "@/components/centered";
import { Button } from "@/components/ui/button";

export default function ErrorPage() {
  return (
    <Centered
      title="This page didn't load"
      intro="Something went wrong on our side. Your data is safe. Try again in a moment."
    >
      <Button className="h-11 md:h-9" onClick={() => window.location.reload()}>
        Try again
      </Button>
    </Centered>
  );
}
