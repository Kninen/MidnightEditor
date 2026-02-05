// Sample React/TSX file for syntax highlight testing

import React from "react";

interface Props {
  name: string;
  count?: number;
}

const Greeting: React.FC<Props> = ({ name, count = 1 }) => {
  return (
    <div className="greeting">
      <h1>Hello, {name}!</h1>
      <p>Count: {count}</p>
    </div>
  );
};

export default Greeting;
