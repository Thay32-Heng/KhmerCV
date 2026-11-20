import { requestOpenExternalUrl } from "@canva/platform";
import { fireEvent, screen } from "@testing-library/react";
import { App, APP_URL } from "src/intents/design_editor/app";
import { renderInTestProvider } from "src/utils/test_render";

describe("KhmerCV panel", () => {
  const mockRequestOpenExternalUrl = jest.mocked(requestOpenExternalUrl);

  beforeEach(() => {
    jest.resetAllMocks();
    mockRequestOpenExternalUrl.mockResolvedValue({ status: "completed" });
  });

  it("shows the app name and the shortcut button", () => {
    renderInTestProvider(<App />);

    expect(screen.getByText("KhmerCV AI")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Open KhmerCV AI" }),
    ).toBeTruthy();
  });

  it("opens the KhmerCV website when the button is pressed", () => {
    renderInTestProvider(<App />);

    fireEvent.click(screen.getByRole("button", { name: "Open KhmerCV AI" }));

    expect(mockRequestOpenExternalUrl).toHaveBeenCalledWith({ url: APP_URL });
  });
});
