package com.jzo2o.orders.core;

import java.util.Map;

/** Each strategy defines an allowed actor/state pair; the manager supplies the transaction. */
interface OrderCancelStrategy {
    String key();
    void cancel(OrderCancelStrategyManager.Context context);
}
