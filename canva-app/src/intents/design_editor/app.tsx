import { Button, Rows, Text, Title } from "@canva/app-ui-kit";
import { requestOpenExternalUrl } from "@canva/platform";
import { FormattedMessage, useIntl } from "react-intl";
import * as styles from "styles/components.css";

export const APP_URL = "https://khmercv-volunteer-app.vercel.app";

export const App = () => {
  const intl = useIntl();
  const openApp = async () => {
    await requestOpenExternalUrl({ url: APP_URL });
  };

  return (
    <div className={styles.scrollContainer}>
      <Rows spacing="2u">
        <Title size="small">
          <FormattedMessage
            defaultMessage="KhmerCV AI"
            description="Name of the app shown at the top of the panel"
          />
        </Title>
        <Text>
          <FormattedMessage
            defaultMessage="Turns a volunteer's Khmer CV into a reviewed English CV, then imports the finished CV back into Canva as an editable design."
            description="One sentence describing what the app does"
          />
        </Text>
        <Text size="small">
          <FormattedMessage
            defaultMessage="This panel is a shortcut only. The CV is written, translated and reviewed on the KhmerCV website, where the volunteer approves every field."
            description="Explains that the panel only opens the website"
          />
        </Text>
        <Button variant="primary" onClick={openApp} stretch>
          {intl.formatMessage({
            defaultMessage: "Open KhmerCV AI",
            description: "Button that opens the KhmerCV website in a new tab",
          })}
        </Button>
      </Rows>
    </div>
  );
};
